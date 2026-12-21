import os
import unittest
from unittest.mock import Mock, patch
from telegram_bot import send_signal, format_signal, TelegramDeliveryError

class TelegramTests(unittest.TestCase):
    def setUp(self):
        self.signal = dict(position_id='123', question='Example?', outcome='Yes',
                           price=.95, due_at=90, end_at=100,
                           url='https://polymarket.com/event/example')
        self.db = Mock()
        self.db.set.return_value = True
        self.post = Mock()
        self.post.return_value.ok = True
        self.post.return_value.json.return_value = {'ok': True}
        self.env = patch.dict(os.environ, {'MARKETLAB_TELEGRAM_BOT_TOKEN':'test-token',
                                          'MARKETLAB_TELEGRAM_CHAT_ID':'123'})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_send(self):
        self.assertEqual(send_signal(self.db, self.signal, now=95, post=self.post), 'sent')
        self.assertIn('95.00%', self.post.call_args.kwargs['json']['text'])

    def test_duplicate(self):
        self.db.set.return_value = False
        self.assertEqual(send_signal(self.db, self.signal, now=95, post=self.post), 'duplicate_or_pending')
        self.post.assert_not_called()

    def test_outside_window(self):
        self.assertEqual(send_signal(self.db, self.signal, now=89, post=self.post), 'outside_window')
        self.assertEqual(send_signal(self.db, self.signal, now=100, post=self.post), 'outside_window')
        self.post.assert_not_called()

    def test_rejected(self):
        self.post.return_value.ok = False
        self.post.return_value.status_code = 400
        self.post.return_value.json.return_value = {'ok': False}
        with self.assertRaises(TelegramDeliveryError):
            send_signal(self.db, self.signal, now=95, post=self.post)
        self.db.eval.assert_called_once()

    def test_untrusted_link(self):
        self.signal['url'] = 'https://example.com'
        self.assertNotIn('example.com', format_signal(self.signal, 95))
