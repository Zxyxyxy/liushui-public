"""Recommendation analytics is isolated, permission checked, and content-minimal."""
import uuid
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from test_admin_commerce import srv, db, auth, admin_api
import conversation_records
import skill_recommendations as recs


class SkillRecommendationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        admin_api.bootstrap('recommendation-owner@example.test', 'isolated-password-123')
        cls.client = srv.app.test_client()
        token = cls.client.post('/api/auth/login', json={
            'email': 'recommendation-owner@example.test', 'password': 'isolated-password-123'}).get_json()['token']
        cls.admin = {'Authorization': 'Bearer ' + token}

    def setUp(self):
        self.uid = db.register_user(str(uuid.uuid4()) + '@example.test', 'unused', 'test',
                                   db.create_invite_codes(1)[0])['id']
        self.headers = {'Authorization': 'Bearer ' + auth.issue_token(self.uid)}

    def test_agent_decision_records_source_and_existing_retrieval_score(self):
        from graph import agent
        skill = SimpleNamespace(name='测试简历整理 Skill', group='')
        executor = SimpleNamespace(skill_prompts={'resume-test': {}})
        snapshot = {
            '_skills': {'resume-test': skill}, '_executor': executor,
            '_search': lambda query, top_k: [{'skill_id': 'resume-test', 'score': 0.42}],
        }
        with agent.use_snapshot(snapshot):
            mentioned = agent.recommendation_details('可以使用测试简历整理 Skill。', ['帮我整理简历'])
            fallback = agent.recommendation_details('我先帮你梳理一下需求。', ['帮我整理简历'])
            no_fallback = agent.recommendation_details('我先帮你梳理一下需求。', ['帮我整理简历'], fallback=False)
        self.assertEqual(mentioned['source'], 'assistant_name_match')
        self.assertIsNone(mentioned['candidates'][0]['retrieval_score'])
        self.assertEqual(fallback['source'], 'keyword_search')
        self.assertEqual(fallback['candidates'][0]['retrieval_score'], 0.42)
        self.assertEqual(no_fallback['source'], 'fallback_disabled')
        self.assertFalse(no_fallback['candidates'])

    def make_attempt(self, *, decision=None, route='chat', route_skill='', scene='study'):
        thread = db.create_thread(self.uid, '推荐统计测试', scene)
        turn = conversation_records.start_turn(thread, self.uid, scene, '只在原会话保存的提问')
        conversation_records.Recorder(turn).finish('success', [
            {'role': 'user', 'content': '只在原会话保存的提问'},
            {'role': 'assistant', 'content': '完成'}])
        attempt = recs.create_attempt(
            user_id=self.uid, thread_id=thread, turn_id=turn, scene=scene,
            decision=decision or {'source': 'no_match', 'eligible': True, 'candidates': []},
            intent_route=route, intent_skill_id=route_skill, attachment_count=1)
        recs.mark_delivered(attempt, turn)
        return thread, turn, attempt


    def test_card_funnel_admin_metrics_and_privacy(self):
        thread, turn, attempt = self.make_attempt(decision={
            'source': 'keyword_search', 'eligible': True,
            'candidates': [{'skill_id': 'ppt-outline', 'match_method': 'keyword_search',
                            'retrieval_score': 0.7}],
            'displayed': [{'skill_id': 'ppt-outline', 'base_skill_id': 'ppt-outline',
                           'is_primary': True, 'match_method': 'keyword_search', 'retrieval_score': 0.7}],
        })
        for event in ('exposure', 'exposure', 'click', 'form_open'):
            response = self.client.post(f'/api/skill-recommendations/{attempt}/events', headers=self.headers,
                                        json={'event_type': event, 'skill_id': 'ppt-outline',
                                              'event_id': f'{event}-{uuid.uuid4().hex}',
                                              'message': 'must not be persisted'})
            self.assertEqual(response.status_code, 200, response.get_json())
        recs.record_server_event(attempt_id=attempt, user_id=self.uid, event_type='run_started',
                                 skill_id='ppt-outline', turn_id='run-1')
        recs.record_server_event(attempt_id=attempt, user_id=self.uid, event_type='run_succeeded',
                                 skill_id='ppt-outline', turn_id='run-1')

        other = db.register_user(str(uuid.uuid4()) + '@example.test', 'unused', 'other',
                                 db.create_invite_codes(1)[0])
        other_headers = {'Authorization': 'Bearer ' + auth.issue_token(other['id'])}
        denied = self.client.post(f'/api/skill-recommendations/{attempt}/events', headers=other_headers,
                                  json={'event_type': 'click', 'skill_id': 'ppt-outline'})
        self.assertEqual(denied.status_code, 404)
        self.assertEqual(self.client.post(f'/api/skill-recommendations/{attempt}/events', headers=self.headers,
                                          json={'event_type': 'click', 'skill_id': 'resume-fix'}).status_code, 404)

        response = self.client.get('/api/admin/skill-recommendation-analytics?days=all', headers=self.admin)
        self.assertEqual(response.status_code, 200, response.get_json())
        data = response.get_json()
        row = next(x for x in data['by_skill'] if x['skill_id'] == 'ppt-outline')
        self.assertEqual(row['recommendations'], 1)
        self.assertEqual(row['exposures'], 1)
        self.assertEqual(row['clicks'], 1)
        self.assertEqual(row['forms'], 1)
        self.assertEqual(row['runs'], 1)
        self.assertEqual(row['successes'], 1)
        self.assertEqual(row['avg_retrieval_score'], 0.7)
        totals = data['totals']
        self.assertEqual(totals['推荐率 %'], round(totals['有推荐轮次'] / totals['可推荐轮次'] * 100, 1))
        serialized = str(data)
        self.assertNotIn('只在原会话保存的提问', serialized)
        self.assertNotIn('must not be persisted', serialized)

        detail = self.client.get('/api/admin/conversations/' + thread, headers=self.admin).get_json()
        recommendation = detail['turns'][0]['recommendation']
        self.assertEqual(recommendation['candidates'][0]['skill_id'], 'ppt-outline')
        self.assertIn('exposure', [event['event_type'] for event in recommendation['events']])

    def test_automatic_skill_route_is_separate_and_deletes_with_thread(self):
        thread, turn, attempt = self.make_attempt(decision={
            'source': 'automatic_skill_route', 'eligible': False, 'route_ui': 'form',
            'candidates': [],
            'displayed': [{'skill_id': 'resume-fix', 'base_skill_id': 'resume-fix',
                           'is_primary': False, 'match_method': 'automatic_route_option'}],
        }, route='skill', route_skill='resume-fix', scene='job')
        recs.record_server_event(attempt_id=attempt, user_id=self.uid, event_type='run_started',
                                 skill_id='resume-fix', turn_id='run-2')
        recs.record_server_event(attempt_id=attempt, user_id=self.uid, event_type='run_succeeded',
                                 skill_id='resume-fix', turn_id='run-2')
        data = self.client.get('/api/admin/skill-recommendation-analytics?days=all&scene=job&route=skill',
                               headers=self.admin).get_json()
        row = next(x for x in data['by_route_skill'] if x['skill_id'] == 'resume-fix')
        self.assertEqual(row['routes'], 1)
        self.assertEqual(row['forms_shown'], 1)
        self.assertEqual(row['runs'], 1)
        self.assertEqual(row['successes'], 1)
        self.assertEqual(data['totals']['可推荐轮次'], 0)
        self.assertTrue(db.delete_thread(thread, self.uid))
        with db._conn() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM skill_recommendation_attempts WHERE id=?',
                                        (attempt,)).fetchone()[0], 0)

    def test_run_without_ui_event_is_marked_as_inferred_funnel(self):
        skill_id = 'inferred-' + uuid.uuid4().hex
        thread, turn, attempt = self.make_attempt(decision={
            'source': 'assistant_name_match', 'eligible': True,
            'candidates': [{'skill_id': skill_id, 'match_method': 'assistant_reply_name_match'}],
        })
        recs.record_server_event(attempt_id=attempt, user_id=self.uid, event_type='run_started',
                                 skill_id=skill_id, turn_id='run-inferred')
        data = recs.analytics('all', skill=skill_id)
        self.assertEqual(data['totals']['补记曝光卡'], 1)
        self.assertEqual(data['totals']['卡片点击'], 1)
        self.assertEqual(data['totals']['打开表单'], 1)
        row = next(item for item in data['by_skill'] if item['skill_id'] == skill_id)
        self.assertEqual(row['inferred_exposures'], 1)
        self.assertEqual(row['click_rate'], 100)

    def test_skill_path_keeps_skill_unit_and_separates_entry_sources(self):
        _, _, first = self.make_attempt(decision={
            'source': 'keyword_search', 'eligible': True,
            'candidates': [{'skill_id': 'path-skill', 'match_method': 'keyword_search'}],
        }, scene='study')
        attribution = 'market-' + uuid.uuid4().hex
        self.assertTrue(recs.record_entry_event(attribution_id=attribution, user_id=self.uid,
                                                skill_id='path-skill', scene='study',
                                                source='market_search', event_type='entry_open'))
        self.assertTrue(recs.record_entry_event(attribution_id=attribution, user_id=self.uid,
                                                skill_id='path-skill', scene='study',
                                                source='market_search', event_type='chat_loaded'))
        self.assertTrue(recs.record_attributed_run(attribution_id=attribution, user_id=self.uid,
                                                   skill_id='path-skill', event_type='run_started',
                                                   thread_id='thread-path', turn_id='run-path'))
        self.assertTrue(recs.record_attributed_run(attribution_id=attribution, user_id=self.uid,
                                                   skill_id='path-skill', event_type='run_succeeded',
                                                   thread_id='thread-path', turn_id='run-path'))
        # A second eligible turn has no candidate. It remains in the overall
        # denominator, so the selected Skill's recommendation rate is 50%.
        self.make_attempt(scene='study')
        data = recs.skill_path_analytics('all', scene='study', skill='path-skill')
        self.assertGreaterEqual(data['eligible_turns'], 2)
        self.assertEqual(data['selected_skill_id'], 'path-skill')
        summary = next(row for row in data['skills'] if row['skill_id'] == 'path-skill')
        self.assertEqual(summary['recommendations'], 1)
        self.assertEqual(summary['recommendation_rate'], round(100 / data['eligible_turns'], 1))
        market = next(row for row in data['paths'] if row['source'] == 'market_search')
        self.assertEqual(market['entries'], 1)
        self.assertEqual(market['clicks'], 1)
        self.assertEqual(market['runs'], 1)
        self.assertEqual(market['successes'], 1)

    def test_skill_path_includes_intent_route_without_recommendation_candidate(self):
        thread, turn, attempt = self.make_attempt(decision={
            'source': 'automatic_skill_route', 'eligible': False, 'route_ui': 'form',
            'candidates': [],
            'displayed': [{'skill_id': 'direct-route-skill', 'base_skill_id': 'direct-route-skill',
                           'is_primary': False, 'match_method': 'automatic_route_option'}],
        }, route='skill', route_skill='direct-route-skill', scene='job')
        self.assertTrue(recs.record_server_event(attempt_id=attempt, user_id=self.uid,
                                                   event_type='run_started', skill_id='direct-route-skill',
                                                   turn_id=turn))
        # A second route was detected, but it did not show an operation entry.
        # The open-to-run denominator must be the one shown entry, not two routes.
        self.make_attempt(decision={
            'source': 'automatic_skill_route', 'eligible': False, 'route_ui': '',
            'candidates': [], 'displayed': [],
        }, route='skill', route_skill='direct-route-skill', scene='job')
        data = recs.skill_path_analytics('all', scene='job', skill='direct-route-skill')
        self.assertEqual(data['selected_skill_id'], 'direct-route-skill')
        self.assertEqual(data['eligible_turns'], 0)
        intent = next(row for row in data['paths'] if row['source'] == 'agent_intent_route')
        self.assertEqual(intent['entries'], 2)
        self.assertEqual(intent['users'], 1)
        self.assertEqual(intent['exposures'], 1)
        self.assertEqual(intent['runs'], 1)
        self.assertEqual(intent['route_to_open_rate'], 50)
        self.assertEqual(intent['open_to_run_rate'], 100)
        self.assertEqual(intent['route_to_run_rate'], 50)
        for skill_query in ('', '&skill=direct-route-skill'):
            for stage in ('route', 'exposure', 'run_started'):
                response = self.client.get('/api/admin/conversations?days=all&path_source=agent_intent_route&path_stage=' + stage + skill_query, headers=self.admin)
                self.assertEqual(response.status_code, 200, response.get_json())
                self.assertIn(thread, [row['id'] for row in response.get_json()['items']])

    def test_entry_funnel_period_uses_entry_open_cohort(self):
        attribution = 'cohort-' + uuid.uuid4().hex
        recs.record_entry_event(attribution_id=attribution, user_id=self.uid,
                                skill_id='cohort-skill', scene='study',
                                source='market_browse', event_type='entry_open')
        recs.record_entry_event(attribution_id=attribution, user_id=self.uid,
                                skill_id='cohort-skill', scene='study',
                                source='market_browse', event_type='chat_loaded')
        recs.record_attributed_run(attribution_id=attribution, user_id=self.uid,
                                   skill_id='cohort-skill', event_type='run_started',
                                   thread_id='thread-cohort', turn_id='run-cohort')
        with db._conn() as c:
            old = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
            c.execute("UPDATE skill_entry_events SET created_at=? WHERE attribution_id=? AND event_type='entry_open'",
                      (old, attribution))
        self.assertEqual(recs.entry_path_analytics(30, skill='cohort-skill'), [])
        all_time = recs.entry_path_analytics('all', skill='cohort-skill')
        self.assertEqual(all_time[0]['entries'], 1)
        self.assertEqual(all_time[0]['chat_loads'], 1)
        self.assertEqual(all_time[0]['runs'], 1)

    def test_each_skill_path_stage_filters_to_related_conversation_turn(self):
        thread, origin_turn, attempt = self.make_attempt(decision={
            'source': 'keyword_search', 'eligible': True,
            'candidates': [{'skill_id': 'journey-skill', 'match_method': 'keyword_search'}],
            'displayed': [{'skill_id': 'journey-skill', 'base_skill_id': 'journey-skill',
                           'is_primary': True, 'match_method': 'keyword_search'}],
        }, scene='study')
        recs.record_client_event(attempt_id=attempt, user_id=self.uid, event_type='click', skill_id='journey-skill')
        run_turn = conversation_records.start_turn(thread, self.uid, 'study', '使用 Skill', kind='run', skill_id='journey-skill')
        conversation_records.Recorder(run_turn).finish('success', [
            {'role': 'user', 'content': '使用 Skill'}, {'role': 'assistant', 'content': '已完成'}])
        recs.record_server_event(attempt_id=attempt, user_id=self.uid, event_type='run_started',
                                 skill_id='journey-skill', turn_id=run_turn)
        recs.record_server_event(attempt_id=attempt, user_id=self.uid, event_type='run_succeeded',
                                 skill_id='journey-skill', turn_id=run_turn)

        second_run = conversation_records.start_turn(thread, self.uid, 'study', '再次使用 Skill', kind='run', skill_id='journey-skill')
        conversation_records.Recorder(second_run).finish('success', [
            {'role': 'user', 'content': '再次使用 Skill'}, {'role': 'assistant', 'content': '已完成'}])
        other_scene_run = conversation_records.start_turn(thread, self.uid, 'job', '其他场景使用 Skill', kind='run', skill_id='journey-skill')
        conversation_records.Recorder(other_scene_run).finish('success', [
            {'role': 'user', 'content': '其他场景使用 Skill'}, {'role': 'assistant', 'content': '已完成'}])

        usage = recs.skill_path_analytics('all', scene='study', skill='journey-skill')
        self.assertEqual(usage['usage_users'], 1, '同一自然用户多次运行同一个 Skill 只计一次')
        self.assertEqual(usage['usage_runs'], 2, '实际运行次数仍按轮次累计')
        subskill_turn = conversation_records.start_turn(thread, self.uid, 'study', '调用另一个 Skill')
        recorder = conversation_records.Recorder(subskill_turn)
        recorder.event({'type': 'tool_start', 'skill_id': 'nested-skill'})
        recorder.finish('success', [{'role': 'user', 'content': '调用另一个 Skill'}])
        nested_usage = recs.skill_path_analytics('all', scene='study', skill='nested-skill')
        self.assertEqual((nested_usage['usage_users'], nested_usage['usage_runs']), (1, 1),
                         '嵌套工具调用也应进入该 Skill 的自然用户和运行统计')

        click_page = self.client.get('/api/admin/conversations?days=all&skill=journey-skill&path_source=agent_recommendation&path_stage=click', headers=self.admin)
        self.assertEqual(click_page.status_code, 200, click_page.get_json())
        click_match = next(item for item in click_page.get_json()['items'] if item['id'] == thread)
        self.assertEqual(click_match['matched_turn_id'], origin_turn)

        run_page = self.client.get('/api/admin/conversations?days=all&skill=journey-skill&path_source=agent_recommendation&path_stage=run_started', headers=self.admin)
        self.assertEqual(run_page.status_code, 200, run_page.get_json())
        run_match = next(item for item in run_page.get_json()['items'] if item['id'] == thread)
        self.assertEqual(run_match['matched_turn_id'], run_turn)

        attribution = 'context-' + uuid.uuid4().hex
        self.assertTrue(recs.record_entry_event(attribution_id=attribution, user_id=self.uid,
            skill_id='journey-skill', scene='study', source='market_search', event_type='entry_open'))
        self.assertTrue(recs.record_entry_event(attribution_id=attribution, user_id=self.uid,
            skill_id='journey-skill', scene='study', source='market_search', event_type='chat_loaded', thread_id=thread))
        market_page = self.client.get('/api/admin/conversations?days=all&skill=journey-skill&path_source=market_search&path_stage=chat_loaded', headers=self.admin)
        self.assertEqual(market_page.status_code, 200, market_page.get_json())
        self.assertTrue(any(item['id'] == thread for item in market_page.get_json()['items']))
        for source, stage in (('agent_recommendation', 'click'), ('agent_recommendation', 'run_started'),
                              ('market_search', 'exposure'), ('market_search', 'chat_loaded')):
            response = self.client.get(f'/api/admin/conversations?days=all&path_source={source}&path_stage={stage}', headers=self.admin)
            self.assertEqual(response.status_code, 200, response.get_json())
            self.assertIn(thread, [row['id'] for row in response.get_json()['items']])

        skill_records = self.client.get(f'/api/admin/user-interaction-analytics?days=all&user_id={self.uid}&record_kind=skill', headers=self.admin).get_json()
        self.assertTrue(all(row['kind'] == 'chat' for row in skill_records['records']))
        self.assertNotIn(origin_turn, [row['id'] for row in skill_records['records']], '推荐候选不应被当成执行')
        preference = next(row for row in skill_records['items'][0]['skill_preferences'] if row['skill_id'] == 'journey-skill')
        self.assertEqual(preference['runs'], 3)
        executed = self.client.get(f'/api/admin/conversations?days=all&user_id={self.uid}&skill=journey-skill&skill_scope=executed', headers=self.admin).get_json()
        self.assertEqual(executed['totals']['turns'], 3)
        self.assertIn(executed['items'][0]['matched_turn_id'], (run_turn, second_run, other_scene_run))

        details = self.client.get('/api/admin/conversations/' + thread, headers=self.admin).get_json()
        run_record = next(turn for turn in details['turns'] if turn['id'] == run_turn)
        self.assertIn('run_started', [event['event_type'] for event in run_record['path_attributions']])
        self.assertTrue(any(event['event_type'] == 'chat_loaded' for turn in details['turns'] for event in turn['path_attributions']))


if __name__ == '__main__':
    unittest.main(verbosity=2)
