"""Offline integration and accounting checks. Uses a temporary DB, never calls a model."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
TEST_DIR=tempfile.TemporaryDirectory()
os.environ['LIUSHUI_DB_PATH']=str(Path(TEST_DIR.name)/'test.db')
os.environ['AUTH_SECRET']='isolated-test-secret'
# Prevent dotenv/model configuration from the real runtime being loaded.
os.chdir(TEST_DIR.name)
for key in ('OPENAI_API_KEY','DASHSCOPE_API_KEY','DEEPSEEK_API_KEY'):
    os.environ.pop(key,None)
import model_settings
model_settings.PATH=Path(TEST_DIR.name)/'model-settings.json'
import simple_server as srv
import db, commerce, admin_api, auth, posts_db

class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        admin_api.bootstrap('owner@example.test','isolated-password-123')
        cls.client=srv.app.test_client()
        login=cls.client.post('/api/auth/login',json={'email':'owner@example.test','password':'isolated-password-123'}).get_json()
        cls.admin={'Authorization':'Bearer '+login['token']}

    def user(self):
        import uuid
        code=db.create_invite_codes(1)[0]
        u=db.register_user(str(uuid.uuid4())+'@example.test','unused-hash','test',code)
        return u['id'],{'Authorization':'Bearer '+auth.issue_token(u['id'])}

    def test_01_auth_separation_and_viewer(self):
        uid,headers=self.user()
        self.assertEqual(self.client.get('/api/admin/users').status_code,401)
        self.assertEqual(self.client.get('/api/admin/users',headers=headers).status_code,403)
        self.assertEqual(self.client.get('/api/credits',headers=self.admin).status_code,200)
        reader=db.register_user('reader@example.test',auth.hash_password('reader-password-123'),'reader',db.create_invite_codes(1)[0])
        r=self.client.post('/api/admin/administrators',headers=self.admin,json={'user_id':reader['id'],'role':'viewer'})
        self.assertEqual(r.status_code,200)
        token=self.client.post('/api/auth/login',json={'email':'reader@example.test','password':'reader-password-123'}).get_json()['token']
        vh={'Authorization':'Bearer '+token}
        self.assertEqual(self.client.get('/api/admin/users',headers=vh).status_code,200)
        self.assertEqual(self.client.post('/api/admin/credits',headers=vh,json={}).status_code,403)
        self.assertEqual(self.client.get('/api/admin/administrators',headers=vh).status_code,403)

    def test_02_batch_idempotency_partial_results_and_isolation(self):
        uid,h=self.user();other,oh=self.user()
        data={'batch_id':'test-batch-0001','user_ids':[uid,'missing-user'],'amount':35,'reason':'补偿测试','source':'compensation'}
        for _ in range(2):
            r=self.client.post('/api/admin/credits',headers=self.admin,json=data)
            self.assertEqual(r.status_code,200,r.get_json())
            self.assertEqual(sorted(x['status'] for x in r.get_json()['items']),['failed','success'])
        self.assertEqual(self.client.get('/api/credits',headers=h).get_json()['balance'],235)
        self.assertEqual(self.client.get('/api/credits',headers=oh).get_json()['balance'],200)
        self.assertEqual(self.client.post('/api/admin/credits',headers=self.admin,json={**data,'amount':99}).status_code,400)
        self.assertEqual(self.client.get('/api/credits?user_id='+uid,headers=oh).get_json()['balance'],200)

    def test_03_package_claim_snapshot_and_atomic_concurrency(self):
        uid,h=self.user()
        p={'name':'体验权益','kind':'free','price_cents':0,'credits':50,'valid_days':7,'benefits':['50 积分'],'status':'active'}
        r=self.client.post('/api/admin/packages',headers=self.admin,json=p);self.assertEqual(r.status_code,200,r.get_json());package=r.get_json()['item']
        def claim(_):return commerce.claim_free(uid,package['id'],'claim-same-request')
        with ThreadPoolExecutor(max_workers=8) as pool: orders=list(pool.map(claim,range(8)))
        self.assertEqual(len({o['id'] for o in orders}),1)
        self.assertEqual(db.get_balance(uid),250)
        self.assertEqual(len(commerce.wallet(uid)['entitlements']),1)
        r=self.client.patch('/api/admin/packages/'+package['id'],headers=self.admin,json={**p,'credits':80,'version':1});self.assertEqual(r.status_code,200)
        old=self.client.get('/api/admin/orders',headers=self.admin).get_json()['items'][0]
        self.assertEqual(old['snapshot']['credits'],50)
        self.assertEqual(self.client.patch('/api/admin/packages/'+package['id'],headers=self.admin,json={**p,'version':1}).status_code,400)
        self.assertEqual(self.client.post('/api/packages/'+package['id']+'/claim',headers=h,json={'request_key':'second-request'}).status_code,400)
        self.assertEqual(self.client.post('/api/admin/packages',headers=self.admin,json={**p,'kind':'credits','price_cents':100}).status_code,400)

    def test_04_concurrent_spend_expiry_and_refund(self):
        uid,_=self.user()
        def spend(i):
            try: db.spend_credits(uid,20,'run',str(i));return 1
            except db.InsufficientCredits:return 0
        with ThreadPoolExecutor(max_workers=20) as pool: counts=list(pool.map(spend,range(30)))
        self.assertEqual(sum(counts),10);self.assertEqual(db.get_balance(uid),0)
        expired=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat()
        future=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()
        commerce.grant(uid,50,'expiring','expiry-check','gift',future)
        commerce.spend(uid,30,'consume','expiring-run')
        with db._conn() as c:c.execute('UPDATE credit_lots SET expires_at=? WHERE user_id=? AND ref=?',(expired,uid,'expiry-check'))
        self.assertEqual(commerce.balance(uid),0)
        self.assertEqual(commerce.refund(uid,'expiring-run','refund'),0)
        self.assertEqual(commerce.refund(uid,'expiring-run','refund'),0)
        with db._conn() as c:
            self.assertEqual(c.execute('SELECT SUM(remaining) FROM credit_lots WHERE user_id=?',(uid,)).fetchone()[0],0)

    def test_05_legacy_migration_preserves_balance_and_history(self):
        uid,_=self.user()
        with db._conn() as c:
            c.execute('DELETE FROM credit_lots WHERE user_id=?',(uid,));c.execute('DELETE FROM credit_migrations WHERE user_id=?',(uid,))
            before=c.execute('SELECT COUNT(*) FROM ledger WHERE user_id=?',(uid,)).fetchone()[0]
        self.assertEqual(commerce.balance(uid),200)
        self.assertEqual(commerce.balance(uid),200)
        with db._conn() as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM ledger WHERE user_id=?',(uid,)).fetchone()[0],before)
        self.assertEqual(commerce.wallet(uid)['lots'][0]['source'],'legacy')

    def test_06_user_restriction_and_tickets(self):
        uid,h=self.user()
        r=self.client.post('/api/feedback',headers=h,json={'subject':'帮助','body':'测试反馈'});self.assertEqual(r.status_code,200)
        tid=r.get_json()['items'][0]['id']
        self.assertEqual(self.client.patch('/api/admin/tickets/'+tid,headers=self.admin,json={'reply':'已处理','status':'closed'}).status_code,200)
        self.assertEqual(self.client.get('/api/feedback',headers=h).get_json()['items'][0]['reply'],'已处理')
        other,oh=self.user();self.assertEqual(self.client.get('/api/feedback',headers=oh).get_json()['items'],[])
        self.assertEqual(self.client.patch('/api/admin/users/'+uid,headers=self.admin,json={'status':'restricted','reason':'test'}).status_code,200)
        self.assertEqual(self.client.get('/api/credits',headers=h).status_code,401)

    def test_07_skill_controls_and_content_visibility(self):
        sid='jd-match'
        r=self.client.patch('/api/admin/skills/'+sid,headers=self.admin,json={'status':'inactive','credits':17,'reason':'test'});self.assertEqual(r.status_code,200)
        self.assertNotIn(sid,[x['id'] for x in self.client.get('/api/skills').get_json()['skills']])
        self.assertFalse(admin_api.skill_available(sid,'job'))
        self.client.patch('/api/admin/skills/'+sid,headers=self.admin,json={'status':'active','credits':17,'reason':'restore'})
        skills=self.client.get('/api/skills').get_json()['skills'];self.assertEqual(next(x for x in skills if x['id']==sid)['credits'],17)
        uid,h=self.user()
        post=posts_db.create_post(uid,'test',{'scene':'job','title':'A post','body':['A useful experience about applying for internship jobs and preparing several interviews']},set(srv.skills_dict))
        self.assertEqual(self.client.patch('/api/admin/content/post/'+post['id'],headers=self.admin,json={'status':'hidden','reason':'test'}).status_code,200)
        self.assertIsNone(posts_db.get_post(post['id']))
        self.assertNotIn(post['id'],[p['id'] for p in posts_db.list_posts()])
        review=db.add_review(sid,uid,'test',5,'review')
        self.client.patch('/api/admin/content/review/'+review['id'],headers=self.admin,json={'status':'hidden','reason':'test'})
        self.assertNotIn(review['id'],[r['id'] for r in db.get_reviews(sid)])
        self.assertEqual(self.client.post('/api/runs',headers=h,json={'skill_id':sid}).status_code,410)

    def test_08_real_analytics_and_audit(self):
        for path in ('users','skills','community','creators'):
            r=self.client.get('/api/admin/analytics/'+path,headers=self.admin);self.assertEqual(r.status_code,200,r.get_json())
        r=self.client.get('/api/admin/audit',headers=self.admin)
        self.assertGreater(len(r.get_json()['items']),0)
        model=self.client.get('/api/admin/model-status',headers=self.admin).get_data(as_text=True)
        self.assertNotIn('isolated-test-secret',model)

    def test_09_model_config_is_private_and_requires_owner(self):
        token=self.client.post('/api/auth/login',json={'email':'reader@example.test','password':'reader-password-123'}).get_json()['token']
        payload={'provider':'openai','model':'test-model','base_url':'https://example.test/v1','api_key':'sk-test-private-config'}
        self.assertEqual(self.client.put('/api/admin/model-settings',headers={'Authorization':'Bearer '+token},json=payload).status_code,403)
        result=self.client.put('/api/admin/model-settings',headers=self.admin,json=payload)
        self.assertEqual(result.status_code,200)
        self.assertEqual(model_settings.PATH.stat().st_mode & 0o777,0o600)
        self.assertNotIn(payload['api_key'],result.get_data(as_text=True))
        self.assertNotIn(payload['api_key'],self.client.get('/api/admin/model-status',headers=self.admin).get_data(as_text=True))
        self.assertNotIn(payload['api_key'],self.client.get('/api/admin/audit',headers=self.admin).get_data(as_text=True))

    def test_10_hidden_content_and_examples_do_not_inflate_counts(self):
        uid,h=self.user()
        baseline=self.client.get('/api/admin/analytics/community',headers=self.admin).get_json()['totals']
        public_before=posts_db.stats()
        post=posts_db.create_post(uid,'test',{'scene':'study','title':'统计口径验收','body':['A detailed study experience and enough useful text for the minimum post length requirement.']},set(srv.skills_dict))
        posts_db.toggle('post_likes',uid,post['id'],True)
        posts_db.get_post(post['id'],count_view=True)
        comment=posts_db.add_comment(uid,'test',post['id'],'A real comment')
        current=self.client.get('/api/admin/analytics/community',headers=self.admin).get_json()['totals']
        self.assertEqual(current['真实用户帖子'],baseline['真实用户帖子']+1)
        self.assertEqual(current['真实评论'],baseline['真实评论']+1)
        self.assertEqual(posts_db.get_post(post['id'])['comments'],1)
        self.client.patch('/api/admin/content/comment/'+comment['id'],headers=self.admin,json={'status':'hidden','reason':'test'})
        self.assertEqual(posts_db.get_post(post['id'])['comments'],0)
        self.client.patch('/api/admin/content/comment/'+comment['id'],headers=self.admin,json={'status':'visible','reason':'restore'})
        self.client.patch('/api/admin/content/post/'+post['id'],headers=self.admin,json={'status':'hidden','reason':'test'})
        self.assertEqual(posts_db.list_comments(post['id']),[])
        self.assertEqual(posts_db.stats(),public_before)
        self.assertEqual(self.client.get('/api/admin/analytics/community',headers=self.admin).get_json()['totals'],baseline)
        for p in posts_db.list_posts():
            if p['official']:
                self.assertEqual(p['authorBadge'],'示例作者')
                self.assertEqual(p['comments'],len(posts_db.list_comments(p['id'])))

    def test_11_credit_rules_apply_to_future_registration_and_posts(self):
        previous=commerce.rules()
        try:
            r=self.client.patch('/api/admin/credit-rules',headers=self.admin,json={'signup':150,'post':12})
            self.assertEqual(r.status_code,200)
            self.assertEqual(self.client.get('/api/posts/stats').get_json()['post_reward'],12)
            uid,h=self.user()
            self.assertEqual(db.get_balance(uid),150)
            payload={'scene':'study','title':'奖励规则验收','body':['This is a useful learning experience with enough information to explain how the study tool helped.']}
            first=self.client.post('/api/posts',headers=h,json=payload)
            self.assertEqual(first.status_code,200,first.get_json())
            self.assertEqual(first.get_json()['reward'],12)
            second=self.client.post('/api/posts',headers=h,json=payload)
            self.assertEqual(second.status_code,200,second.get_json())
            self.assertEqual(second.get_json()['reward'],0)
            self.assertEqual(db.get_balance(uid),162)
            self.client.patch('/api/admin/credit-rules',headers=self.admin,json={'signup':150,'post':0})
            self.assertEqual(self.client.get('/api/posts/stats').get_json()['post_reward'],0)
        finally:
            self.client.patch('/api/admin/credit-rules',headers=self.admin,json=previous)

if __name__=='__main__': unittest.main(verbosity=2)
