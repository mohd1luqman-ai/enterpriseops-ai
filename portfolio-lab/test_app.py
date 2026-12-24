from unittest import TestCase
from fastapi.testclient import TestClient
from app import app
client=TestClient(app)
class ServiceTests(TestCase):
    def test_ready(self):
        self.assertTrue(client.get('/health').json()['ready'])
    def test_route(self):
        self.assertIn('SOP-002',client.get('/search',params={'q':'PACS viewer error'}).json()['matches'][0])
    def test_decline(self):
        self.assertFalse(client.get('/search',params={'q':'Parking badge reimbursement'}).json()['matches'])
    def test_length(self):
        self.assertEqual(client.get('/search',params={'q':'z'*181}).status_code,422)
    def test_metrics(self):
        client.get('/search',params={'q':'EHR session frozen'})
        data=client.get('/metrics').json()
        self.assertGreater(data['window'],0)
        self.assertEqual(set(data),{'p95_ms','window','declined'})
