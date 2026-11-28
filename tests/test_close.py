import unittest
from copy import deepcopy

from tests.test_workday import install, issue, play, play_input, preview, sample_data, seal, seed, successful
from tests.transport import Exhibit


class TestClose(unittest.TestCase):
    def setUp(self):
        self.exhibit = self.enterContext(Exhibit())
        self.sample = sample_data()
        seed(self, self.exhibit, self.sample)
        self.proof = preview(self, self.exhibit, self.sample['capacities'])
        self.release = issue(self, self.exhibit, self.proof)
        self.a, self.b = self.release['orders']['A'], self.release['orders']['B']
        self.frames = self.sample['frames']
        install(self, self.exhibit, self.a)
        install(self, self.exhibit, self.b)

    def _close(self, manifests):
        return self.exhibit.request('office', 'POST', '/close',
                                    {'release_id': self.release['release_id'], 'manifests': manifests})

    def _assert_no_book(self):
        self.assertEqual(self.exhibit.request('office', 'GET', '/books', query={'book_id': 'b1'}),
                         (404, {'error': 'unknown_book'}))

    def test_wrong_or_missing_manifest(self):
        self.assertEqual(self.exhibit.request('A', 'POST', '/room-log', {'order_id': 'unknown', 'request_id': 'end'}),
                         (404, {'error': 'not_loaded'}))
        a = seal(self, self.exhibit, self.a)
        self.assertEqual(self._close({'A': a}), (409, {'error': 'missing_manifests', 'missing': ['B']}))
        self._assert_no_book()
        other = issue(self, self.exhibit, self.proof)['orders']['B']
        install(self, self.exhibit, other)
        wrong = seal(self, self.exhibit, other)
        self.assertEqual(self._close({'A': a, 'B': wrong}), (409, {'error': 'manifest_release_mismatch', 'room': 'B'}))
        self._assert_no_book()
        self.assertEqual(self._close({'A': a, 'B': {**wrong, 'release_id': a['release_id']}}),
                         (409, {'error': 'manifest_order_mismatch', 'room': 'B'}))
        self._assert_no_book()
        b = seal(self, self.exhibit, self.b)
        status, book = self._close({'B': b, 'A': a})
        self.assertEqual(status, 200, book)
        self.assertEqual(book['book_id'], 'b1')
        self.assertEqual(book['manifests'], {'A': a, 'B': b})

    def test_sequence_alignment(self):
        for name in ('first', 'second'):
            play(self, self.exhibit, self.a, name, self.frames['y'])
        a, b = seal(self, self.exhibit, self.a), seal(self, self.exhibit, self.b)
        gap = deepcopy(a)
        gap['receipts'][1]['sequence'] = 3
        dup = deepcopy(a)
        dup['receipts'][1]['request_id'] = 'first'
        for malformed in (gap, dup, {**a, 'last_sequence': 1}):
            with self.subTest(manifest=malformed):
                self.assertEqual(self._close({'A': malformed, 'B': b}),
                                 (409, {'error': 'manifest_sequence_mismatch', 'room': 'A'}))
                self._assert_no_book()
        modified = deepcopy(a)
        modified['receipts'][0]['frame']['sample'] = 3
        self.assertEqual(self._close({'A': modified, 'B': b}),
                         (409, {'error': 'manifest_source_mismatch', 'room': 'A', 'sequence': 1}))
        self._assert_no_book()
        status, book = self._close({'A': a, 'B': b})
        self.assertEqual(status, 200, book)
        self.assertEqual(book['coverage']['A']['played'], a['receipts'])
        self.assertEqual(book['coverage']['B'], {'played': [], 'unplayed': self.b['program']})
        self.assertEqual(b['last_sequence'], 0)

    def test_frozen_book(self):
        y = play(self, self.exhibit, self.a, 'y', self.frames['y'])
        w = play(self, self.exhibit, self.a, 'w', self.frames['w'])
        x = play(self, self.exhibit, self.b, 'x', self.frames['x'])
        a = seal(self, self.exhibit, self.a)
        late = self.exhibit.delay('A', 'POST', '/play', play_input(self.a, 'late', self.frames['x']))
        self.exhibit.restart('A')
        install(self, self.exhibit, self.a)
        self.assertEqual(late.send(), (409, {'error': 'room_sealed'}))
        self.assertEqual(self.exhibit.request('A', 'GET', '/receipt', query={'order_id': a['order_id'], 'request_id': 'late'}),
                         (404, {'error': 'unknown_receipt'}))
        self.assertEqual(successful(self, self.exhibit, 'A', 'GET', '/receipt',
                                    query={'order_id': a['order_id'], 'request_id': 'y'}), y)
        self.assertEqual(play(self, self.exhibit, self.a, 'y', self.frames['y']), y)
        self.assertEqual(seal(self, self.exhibit, self.a, 'end-again'), a)
        b = seal(self, self.exhibit, self.b)
        status, book = self._close({'A': a, 'B': b})
        self.assertEqual(status, 200, book)
        self.assertEqual(book['coverage'], {'A': {'played': [y, w], 'unplayed': [{**self.frames['x'], 'sample': 7}]},
                                            'B': {'played': [x], 'unplayed': []}})
        self.exhibit.restart('office')
        self.assertEqual(self._close({'B': b, 'A': a}), (200, book))
        self.assertEqual(self._close({'A': {**a, 'request_id': 'different'}, 'B': b}),
                         (409, {'error': 'close_book_conflict'}))
        self.assertEqual(successful(self, self.exhibit, 'office', 'GET', '/books', query={'book_id': book['book_id']}), book)

    def test_coverage_preserves_unheard_duplicates(self):
        draft = self.sample['drafts']['A']
        dock_x = {'version': 'ferry-1', 'track': 'dock', 'start': 0, 'end': 1}
        changed = {**draft, 'segments': [dock_x, draft['segments'][0], dock_x]}
        successful(self, self.exhibit, 'office', 'POST', '/drafts', changed)
        release = issue(self, self.exhibit, preview(self, self.exhibit, self.sample['capacities']))
        a, b = release['orders']['A'], release['orders']['B']
        install(self, self.exhibit, a)
        install(self, self.exhibit, b)
        play(self, self.exhibit, b, 'x', self.frames['x'])
        book = successful(self, self.exhibit, 'office', 'POST', '/close',
                          {'release_id': release['release_id'],
                           'manifests': {'A': seal(self, self.exhibit, a), 'B': seal(self, self.exhibit, b)}})
        self.assertEqual(book['coverage']['A'], {'played': [], 'unplayed': [
            {**self.frames['x'], 'sample': 7}, {**self.frames['w'], 'sample': 7}, {**self.frames['x'], 'sample': 7}
        ]})
