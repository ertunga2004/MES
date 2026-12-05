import unittest

from mes_web.giyotin_simulator import GiyotinCutSimulator


class GiyotinCutSimulatorTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.device = GiyotinCutSimulator(lambda: self.now)
        self.order = {'key': 'order-1', 'open': True, 'cutTapesTarget': 2}
        self.shift = {'operator': 'Test'}

    def board(self):
        return self.device.board(self.order, self.shift)

    def submit(self, request_id):
        self.device.submit(self.order, self.shift, self.order['key'], request_id)

    def test_requires_open_order_shift_and_ready_device(self):
        self.assertIn('iş emri', self.device.board(None, self.shift)['reason'])
        self.assertIn('vardiyasını', self.device.board(self.order, None)['reason'])
        self.device.set_device(ready=False)
        self.assertIn('hazır değil', self.board()['reason'])
        with self.assertRaises(ValueError):
            self.submit('one')
        self.device.set_device(connected=False)
        self.assertIn('bağlantısı yok', self.board()['reason'])
        self.device.set_device()
        self.assertTrue(self.board()['canCut'])

    def test_request_start_and_matching_unique_result_are_distinct(self):
        self.submit('one')
        self.assertEqual((self.board()['state'], self.board()['count']), ('requested', 0))
        self.assertFalse(self.device.receive('ACCEPTED', 'one'))
        self.assertFalse(self.device.receive('CUT_DONE', 'another', 'event-1'))
        with self.assertRaises(ValueError):
            self.submit('two')
        self.now = 1
        self.assertEqual((self.board()['state'], self.board()['count']), ('running', 0))
        self.assertTrue(self.device.receive('CUT_DONE', 'one', 'event-1'))
        self.assertFalse(self.device.receive('CUT_DONE', 'one', 'event-1'))
        self.assertEqual((self.board()['state'], self.board()['count']), ('complete', 1))
        with self.assertRaises(ValueError):
            self.submit('one')
        self.submit('two')
        self.assertFalse(self.device.receive('CUT_DONE', 'two', 'event-1'))
        self.now = 6
        self.assertEqual((self.board()['state'], self.board()['count'], self.board()['canCut']), ('complete', 2, False))

    def test_lost_connection_and_timeout_require_review_without_resending(self):
        for failure in ('disconnect', 'timeout'):
            with self.subTest(failure=failure):
                self.now = 0
                self.device = GiyotinCutSimulator(lambda: self.now)
                self.device.set_device(auto_complete=False)
                self.submit('one')
                if failure == 'disconnect':
                    self.device.set_device(connected=False)
                    self.device.set_device()
                else:
                    self.now = 16
                self.assertEqual((self.board()['state'], self.board()['count']), ('review', 0))
                self.assertFalse(self.device.receive('CUT_DONE', 'one', 'late'))
                with self.assertRaisesRegex(ValueError, 'Sonucu doğrulayın'):
                    self.submit('two')
                self.assertEqual(self.device.requests, {'one'})
