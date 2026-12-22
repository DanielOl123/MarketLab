import unittest
from unittest.mock import patch, Mock
import json
from automation import notification_window, load_config, scan

class AutomationTests(unittest.TestCase):
    def test_window(self):
        self.assertEqual(notification_window(0, 100, 89)['due_at'], 90)
        self.assertFalse(notification_window(0, 100, 89)['ready'])
        self.assertTrue(notification_window(0, 100, 90)['ready'])
        self.assertIsNone(notification_window(0, 100, 100))
        self.assertIsNone(notification_window(None, 100, 90))
        self.assertIsNone(notification_window(100, 100, 90))

    def test_saved_filters(self):
        db = Mock()
        db.get.side_effect = lambda key: json.dumps({'sync':'auto'}) if key.endswith(':preferences') else None
        db.hget.return_value = json.dumps({'filters': {'price': [90, 99], 'end': 2}})
        self.assertEqual(load_config(db)['filters']['price'], [90, 99])

    def test_missing_filters(self):
        db = Mock()
        db.get.side_effect = lambda key: json.dumps({'sync':'auto'}) if key.endswith(':preferences') else None
        db.hget.return_value = None
        with self.assertRaises(ValueError):
            load_config(db)

    @patch('automation.discovery_memory_delay', return_value=0)
    @patch('automation.poly_discovery_page')
    def test_pagination(self, page, delay):
        db = Mock()
        db.get.side_effect = lambda key: json.dumps({'sync':'auto'}) if key.endswith(':preferences') else None
        db.hget.side_effect = lambda table, key: json.dumps({'filters': {}}) if 'discovery' in key else None
        page.side_effect = [([], 'next', 100), ([], None, 25)]
        result = scan(db, clock=lambda: 50, sleep=lambda _: None)
        self.assertTrue(result['complete'])
        self.assertEqual(result['scanned'], 125)
        self.assertEqual(result['pages'], 2)

    @patch('automation.poly_discovery_page', return_value=([], 'repeat', 100))
    def test_repeated_cursor(self, page):
        db = Mock()
        db.get.side_effect = lambda key: json.dumps({'sync':'auto'}) if key.endswith(':preferences') else None
        db.hget.side_effect = lambda table, key: json.dumps({'filters': {}}) if 'discovery' in key else None
        with self.assertRaises(RuntimeError):
            scan(db, clock=lambda: 50, sleep=lambda _: None)

    def test_automation_api_disabled(self):
        from fastapi.testclient import TestClient
        from app import app
        with TestClient(app) as client:
            self.assertEqual(client.post('/api/automation/scan', json={}).status_code, 410)
            self.assertEqual(client.get('/api/automation/status').status_code, 410)

if __name__ == '__main__':
    unittest.main()
