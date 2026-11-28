"""Exercise shared login and live privilege changes through the public HTTP interface."""
from test_admin_commerce import srv, db, auth, admin_api
import unittest
import uuid
from itsdangerous import URLSafeTimedSerializer


class UnifiedAdminTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        admin_api.bootstrap('owner@example.test', 'isolated-password-123')
        cls.client = srv.app.test_client()
        response = cls.client.post('/api/auth/login', json={'email': 'owner@example.test', 'password': 'isolated-password-123'}).get_json()
        cls.owner = {'Authorization': 'Bearer ' + response['token']}
        cls.owner_user = response['user']

    def user(self):
        email = str(uuid.uuid4()) + '@example.test'
        response = self.client.post('/api/auth/register', json={
            'email': email, 'password': 'ordinary-password-123', 'nickname': 'test',
            'invite_code': db.create_invite_codes(1)[0], 'role': 'owner', 'admin': {'role': 'owner'},
        })
        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        return result['user'], {'Authorization': 'Bearer ' + result['token']}

    def grant(self, user, role='operator'):
        response = self.client.post('/api/admin/administrators', headers=self.owner,
                                    json={'user_id': user['id'], 'role': role})
        self.assertEqual(response.status_code, 200, response.get_json())
        return next(a for a in response.get_json()['items'] if a['user_id'] == user['id'])

    def test_registration_cannot_grant_privileges(self):
        user, headers = self.user()
        self.assertIsNone(user['admin'])
        for path in ('users', 'administrators', 'credits', 'audit', 'model-status', 'analytics/users'):
            self.assertEqual(self.client.get('/api/admin/' + path, headers=headers).status_code, 403)
            self.assertEqual(self.client.get('/api/admin/' + path).status_code, 401)
        self.assertEqual(self.client.post('/api/admin/credits', headers=headers, json={'role':'owner','user_id':self.owner_user['id']}).status_code, 403)

    def test_same_token_can_use_product_and_authorized_management(self):
        user, headers = self.user()
        self.grant(user)
        self.assertEqual(self.client.get('/api/admin/users', headers=headers).status_code, 200)
        self.assertEqual(self.client.get('/api/credits', headers=headers).status_code, 200)
        identity = self.client.get('/api/auth/me', headers=headers).get_json()['user']
        self.assertEqual(identity['admin']['role'], 'operator')
        self.assertEqual(identity['admin']['user_id'], user['id'])
        # Operator cannot configure credentials or delegate privileges.
        self.assertEqual(self.client.get('/api/admin/administrators', headers=headers).status_code, 403)
        self.assertEqual(self.client.put('/api/admin/model-settings', headers=headers, json={}).status_code, 403)
        self.assertEqual(self.client.post('/api/admin/administrators', headers=headers, json={'user_id': user['id'],'role':'owner'}).status_code, 403)

    def test_demotion_and_revocation_are_immediate(self):
        user, headers = self.user()
        admin = self.grant(user)
        url = '/api/admin/administrators/' + admin['id']
        self.assertEqual(self.client.patch(url, headers=self.owner, json={'active': True, 'role': 'viewer'}).status_code, 200)
        self.assertEqual(self.client.get('/api/admin/users', headers=headers).status_code, 200)
        self.assertEqual(self.client.post('/api/admin/credits', headers=headers, json={}).status_code, 403)
        self.assertEqual(self.client.patch(url, headers=self.owner, json={'active': False}).status_code, 200)
        self.assertEqual(self.client.get('/api/admin/users', headers=headers).status_code, 403)
        self.assertEqual(self.client.get('/api/credits', headers=headers).status_code, 200)
        self.assertIsNone(self.client.get('/api/auth/me', headers=headers).get_json()['user']['admin'])

    def test_restricted_administrator_loses_both_accesses(self):
        user, headers = self.user()
        self.grant(user)
        self.assertEqual(self.client.patch('/api/admin/users/' + user['id'], headers=self.owner,
                                         json={'status':'restricted','reason':'test'}).status_code, 200)
        self.assertEqual(self.client.get('/api/admin/users', headers=headers).status_code, 401)
        self.assertEqual(self.client.get('/api/credits', headers=headers).status_code, 401)

    def test_legacy_and_forged_tokens_fail(self):
        self.assertEqual(self.client.post('/api/admin/login', json={}).status_code, 410)
        token = URLSafeTimedSerializer('isolated-test-secret', salt='liushui-admin-v1').dumps({'aid':self.owner_user['admin']['id'],'v':1})
        for value in (token, 'forged-owner-token'):
            self.assertEqual(self.client.get('/api/admin/users', headers={'Authorization':'Bearer '+value}).status_code, 401)

    def test_owner_cannot_be_disabled_or_restricted(self):
        aid = self.owner_user['admin']['id']
        self.assertEqual(self.client.patch('/api/admin/administrators/' + aid, headers=self.owner, json={'active': False}).status_code, 400)
        self.assertEqual(self.client.patch('/api/admin/users/' + self.owner_user['id'], headers=self.owner, json={'status':'restricted','reason':'test'}).status_code, 400)

    def test_migration_preserves_identity_without_email_auto_link(self):
        user, _ = self.user()
        aid = str(uuid.uuid4())
        with db._conn() as c:
            c.execute('INSERT INTO administrators (id,email,password_hash,role,active,token_version,created_at) VALUES (?,?,?,?,1,1,?)', (aid,user['email'],auth.hash_password('legacy-password-123'),'viewer','2026-01-01'))
        try:
            with self.assertRaises(ValueError): admin_api.migrate_legacy_admins()
            self.assertIsNone(admin_api.admin_for_user(user['id']))
            email = str(uuid.uuid4()) + '@example.test'
            with db._conn() as c: c.execute('UPDATE administrators SET email=? WHERE id=?',(email,aid))
            self.assertEqual(admin_api.migrate_legacy_admins(), 1)
            self.assertEqual(admin_api.migrate_legacy_admins(), 0)
            response = self.client.post('/api/auth/login',json={'email':email,'password':'legacy-password-123'})
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.get_json()['user']['admin']['id'],aid)
            self.assertNotEqual(response.get_json()['user']['id'],user['id'])
            with db._conn() as c: self.assertEqual(c.execute('SELECT password_hash FROM administrators WHERE id=?',(aid,)).fetchone()[0],'')
        finally:
            with db._conn() as c: c.execute('DELETE FROM administrators WHERE id=?',(aid,))

    def test_explicit_legacy_link_keeps_user_password(self):
        user, headers = self.user()
        aid = str(uuid.uuid4())
        with db._conn() as c:
            c.execute('INSERT INTO administrators (id,email,password_hash,role,active,token_version,created_at) VALUES (?,?,?,?,1,1,?)', (aid,user['email'],auth.hash_password('legacy-password-123'),'viewer','2026-01-01'))
        admin_api.link_legacy_admin(aid,user['id'])
        self.assertEqual(self.client.get('/api/admin/me',headers=headers).get_json()['admin']['id'],aid)
        good=self.client.post('/api/auth/login',json={'email':user['email'],'password':'ordinary-password-123'})
        self.assertEqual(good.status_code,200)
        bad=self.client.post('/api/auth/login',json={'email':user['email'],'password':'legacy-password-123'})
        self.assertEqual(bad.status_code,401)


if __name__ == '__main__': unittest.main(verbosity=2)
