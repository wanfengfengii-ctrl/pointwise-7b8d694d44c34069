import unittest

from tests.test_workday import install, issue, play, play_input, preview, sample_data, seal, seed, successful
from tests.transport import Exhibit, ReplyLost


class TestPlayback(unittest.TestCase):
    def setUp(self):
        self.exhibit = self.enterContext(Exhibit())
        self.sample = sample_data()
        seed(self, self.exhibit, self.sample)
        self.release = issue(self, self.exhibit, preview(self, self.exhibit, self.sample['capacities']))
        self.a = self.release['orders']['A']
        self.b = self.release['orders']['B']
        self.frames = self.sample['frames']

    def _confirmations(self):
        return successful(self, self.exhibit, 'office', 'GET', '/releases',
                          query={'release_id': self.release['release_id']})['confirmations']

    def test_wrong_room(self):
        self.assertEqual(self.exhibit.request('B', 'POST', '/load', {'order': self.a}),
                         (409, {'error': 'wrong_room'}))
        request = play_input(self.a, 'wrong', self.frames['x'])
        self.assertEqual(self.exhibit.request('B', 'POST', '/play', request), (404, {'error': 'not_loaded'}))
        self.assertEqual(self._confirmations(), {})
        install(self, self.exhibit, self.b)
        self.assertEqual(set(self._confirmations()), {'B'})
        self.assertEqual(play(self, self.exhibit, self.b, 'right', self.frames['x'])['sequence'], 1)

    def test_release_mismatch(self):
        invalid = {**self.a, 'release_id': 'r77'}
        self.assertEqual(self.exhibit.request('A', 'POST', '/load', {'order': invalid}),
                         (409, {'error': 'order_mismatch'}))
        modified = {**self.a, 'program': self.a['program'][1:]}
        self.assertEqual(self.exhibit.request('A', 'POST', '/load', {'order': modified}),
                         (409, {'error': 'order_mismatch'}))
        wrong_ack = {'release_id': 'r77', 'room': 'A', 'order_id': self.a['order_id']}
        self.assertEqual(self.exhibit.request('office', 'POST', '/internal/load-confirmations', wrong_ack),
                         (409, {'error': 'load_confirmation_mismatch'}))
        self.assertEqual(self._confirmations(), {})
        self.assertEqual(self.exhibit.request('A', 'POST', '/play', play_input(self.a, 'oops', self.frames['x'])),
                         (404, {'error': 'not_loaded'}))

    def test_load_ack(self):
        self.assertEqual(self._confirmations(), {})
        first = install(self, self.exhibit, self.a)
        self.assertEqual(self._confirmations(), {'A': {k: first[k] for k in ('room', 'release_id', 'order_id')}})
        receipt = play(self, self.exhibit, self.a, 'before-replay', self.frames['x'])
        self.exhibit.restart('A')
        self.assertEqual(install(self, self.exhibit, self.a), first)
        self.assertEqual(set(self._confirmations()), {'A'})
        install(self, self.exhibit, self.b)
        self.assertEqual(set(self._confirmations()), {'A', 'B'})
        self.assertEqual(play(self, self.exhibit, self.a, 'before-replay', self.frames['x']), receipt)

    def test_offline_run(self):
        install(self, self.exhibit, self.a)
        install(self, self.exhibit, self.b)
        self.exhibit.stop('office')
        initial = play(self, self.exhibit, self.a, 'first', self.frames['x'])
        self.assertEqual(initial['frame'], {**self.frames['x'], 'sample': 7})
        self.assertEqual(initial['sequence'], 1)
        bad = play_input(self.a, 'outside', self.frames['z'])
        self.assertEqual(self.exhibit.request('A', 'POST', '/play', bad), (409, {'error': 'frame_not_permitted'}))
        query = {'order_id': self.a['order_id'], 'request_id': 'outside'}
        self.assertEqual(self.exhibit.request('A', 'GET', '/receipt', query=query), (404, {'error': 'unknown_receipt'}))
        self.assertEqual(play(self, self.exhibit, self.a, 'second', self.frames['y'])['sequence'], 2)
        self.assertEqual(play(self, self.exhibit, self.b, 'first', self.frames['x'])['sequence'], 1)
        self.assertEqual(self.exhibit.request('B', 'POST', '/play', play_input(self.b, 'w', self.frames['w'])),
                         (409, {'error': 'frame_not_permitted'}))
        self.assertEqual(seal(self, self.exhibit, self.a)['last_sequence'], 2)

    def test_receipt_restart(self):
        install(self, self.exhibit, self.a)
        body = play_input(self.a, 'lost', self.frames['y'])
        query = {'order_id': self.a['order_id'], 'request_id': 'lost'}
        self.assertEqual(self.exhibit.request('A', 'GET', '/receipt', query=query), (404, {'error': 'unknown_receipt'}))
        with self.assertRaises(ReplyLost):
            self.exhibit.delay('A', 'POST', '/play', body).send(drop_reply=True)
        self.exhibit.stop('office')
        self.exhibit.restart('A')
        original = {'order_id': self.a['order_id'], 'request_id': 'lost', 'sequence': 1,
                    'frame': {**self.frames['y'], 'sample': -3}}
        self.assertEqual(successful(self, self.exhibit, 'A', 'GET', '/receipt', query=query), original)
        self.assertEqual(successful(self, self.exhibit, 'A', 'POST', '/play', body), original)
        self.assertEqual(self.exhibit.request('A', 'POST', '/play', {**body, 'frame': self.frames['x']}),
                         (409, {'error': 'play_request_conflict'}))
        self.assertEqual(seal(self, self.exhibit, self.a)['receipts'], [original])
