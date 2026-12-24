import tempfile, unittest, secrets
from unittest.mock import patch
from pathlib import Path
from fastapi.testclient import TestClient
from caredesk import api
from caredesk.security import totp_code
from demo import setup

class ApiTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path=Path(tmp.name)/'db'
        self.patcher=patch.multiple(api, DB=None, JWT_SECRET=secrets.token_urlsafe(40))
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.client=TestClient(api.app)
        self.addCleanup(self.client.close)
        self.path=path

    def login(self,user):
        name,pw,key=setup(self.path,user)
        api.DB=api.CareDeskDB(self.path)
        result=self.client.post('/auth/login',json=dict(username=name,password=pw,totp_code=totp_code(key)))
        self.assertEqual(result.status_code,200)
        return {'Authorization':'Bearer '+result.json()['access_token']}

    def test_owner(self):
        headers=self.login('USR-001')
        own=self.client.get('/tickets/CD-2026-0001',headers=headers)
        self.assertEqual(own.status_code,200)
        self.assertNotIn('description_encrypted',own.json())
        self.assertEqual(self.client.get('/tickets/CD-2026-0002',headers=headers).status_code,404)
        self.assertTrue(api.DB.verify_audit_chain()[0])

    def test_runbooks(self):
        headers=self.login('USR-007')
        for q,expected in [('DICOM','SOP-002'),('xyzzy',None)]:
            result=self.client.get('/runbooks/search',params={'q':q},headers=headers)
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json()[0]['sop_id'] if result.json() else None,expected)

    def test_key_required(self):
        with patch.object(api,'JWT_SECRET',''):
            self.assertEqual(self.client.post('/auth/login',json=dict(username='local',password='temporary',totp_code='123456')).status_code,503)
