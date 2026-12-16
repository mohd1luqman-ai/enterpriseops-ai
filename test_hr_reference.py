import os,tempfile,unittest
from fastapi import HTTPException
import enterpriseops_app as app
class HRTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        app.DB=os.path.join(self.tmp.name,"test.sqlite")
    def tearDown(self):self.tmp.cleanup()
    def test_policy(self):
        self.assertIn("NX-HR-101",app.retrieve("annual leave")["citations"])
        self.assertFalse(app.retrieve("teleportation")["supported"])
    def test_token(self):
        token=app.issue_demo_token("employee-1")
        self.assertEqual(app.actor("Bearer "+token),"employee-1")
        with self.assertRaises(HTTPException):app.actor("Bearer "+token+"x")
    def test_approval(self):
        r=app.leave(app.Leave(days=4),"employee-1")
        self.assertEqual(r["status"],"PENDING_APPROVAL")
        with self.assertRaises(HTTPException) as ctx:app.approve(r["id"],"employee-1")
        self.assertEqual(ctx.exception.status_code,403)
        self.assertEqual(app.approve(r["id"],"manager-1")["status"],"APPROVED")
        with self.assertRaises(HTTPException) as ctx:app.approve(r["id"],"manager-1")
        self.assertEqual(ctx.exception.status_code,409)
