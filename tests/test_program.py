import unittest

from tests.test_workday import describe_program, issue, preview, sample_data, seed, successful
from tests.transport import Exhibit


class TestProgram(unittest.TestCase):
    def setUp(self):
        self.exhibit = self.enterContext(Exhibit())
        self.sample = sample_data()
        seed(self, self.exhibit, self.sample)

    def test_ordered_preview(self):
        proof = preview(self, self.exhibit, self.sample['capacities'])
        expected = {'A': [['ferry-1', 'bridge', 0, 7], ['ferry-1', 'dock', 0, 7], ['ferry-1', 'dock', 1, -3]],
                    'B': [['ferry-1', 'dock', 0, 7]]}
        self.assertEqual(describe_program(proof['rooms']), expected)
        self.assertEqual(proof['rooms']['A']['segments'], self.sample['drafts']['A']['segments'])
        self.assertEqual(describe_program(issue(self, self.exhibit, proof)['orders']), expected)

    def test_import_replay(self):
        audio = self.sample['audio']
        replay = {'version': audio['version'], 'tracks': dict(reversed(tuple(audio['tracks'].items())))}
        self.exhibit.restart('office')
        self.assertEqual(successful(self, self.exhibit, 'office', 'POST', '/recordings', replay),
                         {'version': 'ferry-1', 'tracks': {'bridge': 1, 'dock': 3}})
        changed = {'version': 'ferry-1', 'tracks': {'dock': [8, -3, 0], 'bridge': [7]}}
        self.assertEqual(self.exhibit.request('office', 'POST', '/recordings', changed),
                         (409, {'error': 'version_conflict'}))
        invalid = {'version': 'bad', 'tracks': {'good': [4], 'empty': []}}
        self.assertEqual(self.exhibit.request('office', 'POST', '/recordings', invalid),
                         (400, {'error': 'empty_track', 'track': 'empty'}))
        ref = {'version': 'bad', 'track': 'good', 'position': 0}
        self.assertEqual(self.exhibit.request('office', 'POST', '/source/frame', ref),
                         (404, {'error': 'unknown_track', 'version': 'bad', 'track': 'good'}))
        value = -(2**100 + 13)
        successful(self, self.exhibit, 'office', 'POST', '/recordings',
                   {'version': 'bad', 'tracks': {'good': [value]}})
        self.exhibit.restart('office')
        self.assertEqual(successful(self, self.exhibit, 'office', 'POST', '/source/frame', ref),
                         {**ref, 'sample': value})
        self.assertEqual(successful(self, self.exhibit, 'office', 'POST', '/source/frame', self.sample['frames']['x']),
                         {**self.sample['frames']['x'], 'sample': 7})

    def test_freeze_after_edit(self):
        old = preview(self, self.exhibit, self.sample['capacities'])
        draft = self.sample['drafts']['A']
        updated = {**draft, 'segments': list(reversed(draft['segments']))}
        successful(self, self.exhibit, 'office', 'POST', '/drafts', updated)
        self.exhibit.restart('office')
        release = issue(self, self.exhibit, old)
        history = successful(self, self.exhibit, 'office', 'GET', '/releases',
                             query={'release_id': release['release_id']})
        self.assertEqual(history, release)
        self.assertEqual(history['preview'], old)
        self.assertEqual([frame['track'] for frame in history['orders']['A']['program']], ['bridge', 'dock', 'dock'])
        fresh = preview(self, self.exhibit, self.sample['capacities'])
        self.assertNotEqual(fresh['preview_id'], old['preview_id'])
        self.assertEqual([frame['track'] for frame in fresh['rooms']['A']['program']], ['dock', 'dock', 'bridge'])
        self.assertEqual(successful(self, self.exhibit, 'office', 'GET', '/previews',
                                    query={'preview_id': old['preview_id']}), old)

    def test_out_of_range(self):
        old = preview(self, self.exhibit, self.sample['capacities'])
        draft = self.sample['drafts']['A']
        valid = {'version': 'ferry-1', 'track': 'dock', 'start': 2, 'end': 3}
        bad = {**valid, 'end': 4}
        self.assertEqual(self.exhibit.request('office', 'POST', '/drafts', {**draft, 'segments': [valid, bad]}),
                         (400, {'error': 'invalid_window', 'track': 'dock', 'length': 3}))
        self.exhibit.restart('office')
        self.assertEqual(preview(self, self.exhibit, self.sample['capacities'])['rooms'], old['rooms'])

    def test_half_open_window(self):
        draft = self.sample['drafts']['A']
        window = {'version': 'ferry-1', 'track': 'dock', 'start': 1, 'end': 3}
        successful(self, self.exhibit, 'office', 'POST', '/drafts', {**draft, 'segments': [window, window]})
        zero = {**window, 'start': 3}
        self.assertEqual(self.exhibit.request('office', 'POST', '/drafts', {**draft, 'segments': [zero]}),
                         (400, {'error': 'invalid_window', 'track': 'dock', 'length': 3}))
        missing = {**window, 'track': 'unrecorded'}
        self.assertEqual(self.exhibit.request('office', 'POST', '/drafts', {**draft, 'segments': [missing]}),
                         (404, {'error': 'unknown_track', 'version': 'ferry-1', 'track': 'unrecorded'}))
        proof = preview(self, self.exhibit, {'A': 4, 'B': 1})
        self.assertEqual([(frame['position'], frame['sample']) for frame in proof['rooms']['A']['program']],
                         [(1, -3), (2, 0), (1, -3), (2, 0)])
        self.assertEqual(proof['rooms']['A']['limit']['count'], 4)

    def test_missing_room_and_configured_empty(self):
        successful(self, self.exhibit, 'office', 'POST', '/drafts', {'draft_id': 'short', 'room': 'A', 'segments': []})
        request = {'draft_id': 'short', 'capacities': {'A': 0, 'B': 0}}
        self.assertEqual(self.exhibit.request('office', 'POST', '/previews', request),
                         (409, {'error': 'missing_draft_rooms', 'missing': ['B']}))
        successful(self, self.exhibit, 'office', 'POST', '/drafts', {'draft_id': 'short', 'room': 'B', 'segments': []})
        proof = successful(self, self.exhibit, 'office', 'POST', '/previews', request)
        self.assertEqual(describe_program(issue(self, self.exhibit, proof)['orders']), {'A': [], 'B': []})

    def test_room_cap(self):
        draft = self.sample['drafts']['A']
        successful(self, self.exhibit, 'office', 'POST', '/drafts', {**draft, 'segments': draft['segments'][1:]})
        proof = preview(self, self.exhibit, {'A': 1, 'B': 2})
        self.assertEqual(proof['rooms']['A']['limit'], {'room': 'A', 'count': 2, 'capacity': 1, 'eligible': False})
        self.assertEqual(proof['rooms']['B']['limit'], {'room': 'B', 'count': 1, 'capacity': 2, 'eligible': True})
        self.assertEqual(self.exhibit.request('office', 'POST', '/releases', {'preview_id': proof['preview_id']}),
                         (409, {'error': 'over_capacity', 'rooms': ['A']}))
        self.assertEqual(self.exhibit.request('office', 'GET', '/releases', query={'release_id': 'r1'}),
                         (404, {'error': 'unknown_release'}))
        for room in ('A', 'B'):
            self.assertEqual(self.exhibit.request('office', 'GET', '/orders', query={'order_id': f'r1-{room}'}),
                             (404, {'error': 'unknown_order'}))
        self.assertEqual(self.exhibit.request('office', 'POST', '/releases', {'preview_id': 'p99'}),
                         (404, {'error': 'unknown_preview'}))
        self.assertEqual(issue(self, self.exhibit, preview(self, self.exhibit, {'A': 2, 'B': 1}))['release_id'], 'r1')
