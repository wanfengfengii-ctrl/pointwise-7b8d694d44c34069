import json
import unittest
from pathlib import Path

from tests.transport import Exhibit, ReplyLost


def sample_data():
    sample = Path(__file__).resolve().parents[1] / 'examples' / 'day.json'
    return json.loads(sample.read_text(encoding='utf-8'))


def successful(test, exhibit, endpoint, method, path, payload=None, *, query=None):
    status, result = exhibit.request(endpoint, method, path, payload, query=query)
    test.assertEqual(status, 200, result)
    return result


def seed(test, exhibit, sample):
    successful(test, exhibit, 'office', 'POST', '/recordings', sample['audio'])
    for draft in sample['drafts'].values():
        successful(test, exhibit, 'office', 'POST', '/drafts', draft)


def preview(test, exhibit, capacities):
    return successful(test, exhibit, 'office', 'POST', '/previews',
                      {'draft_id': 'opening', 'capacities': capacities})


def issue(test, exhibit, proof):
    return successful(test, exhibit, 'office', 'POST', '/releases', {'preview_id': proof['preview_id']})


def install(test, exhibit, order):
    result = successful(test, exhibit, order['room'], 'POST', '/load', {'order': order})
    test.assertEqual({key: result[key] for key in ('release_id', 'order_id', 'room')},
                     {key: order[key] for key in ('release_id', 'order_id', 'room')})
    test.assertIs(result['office_confirmed'], True)
    return result


def play_input(order, request_id, ref):
    return {'order_id': order['order_id'], 'request_id': request_id, 'frame': ref}


def play(test, exhibit, order, request_id, ref):
    return successful(test, exhibit, order['room'], 'POST', '/play', play_input(order, request_id, ref))


def seal(test, exhibit, order, request_id='end'):
    return successful(test, exhibit, order['room'], 'POST', '/room-log',
                      {'order_id': order['order_id'], 'request_id': request_id})


def describe_frame(frame):
    return [frame['version'], frame['track'], frame['position'], frame['sample']]


def describe_program(rooms):
    return {room: [describe_frame(frame) for frame in content['program']] for room, content in rooms.items()}


def describe_plays(receipts):
    return [[receipt['sequence'], *describe_frame(receipt['frame'])] for receipt in receipts]


def _scenario(case_id, input_data, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    print('POINTWISE_SCENARIO ' + json.dumps({'case_id': case_id, 'input': input_data, 'expected': expected,
                                            'actual': actual, 'downstream_expected': downstream_expected,
                                            'downstream_actual': downstream_actual, 'code_paths': code_paths,
                                            'oracle': oracle}, ensure_ascii=False, sort_keys=True), flush=True)


class TestWorkday(unittest.TestCase):
    def test_workday(self):
        exhibit = self.enterContext(Exhibit())
        sample = sample_data()
        seed(self, exhibit, sample)
        source = successful(self, exhibit, 'office', 'POST', '/source/frame', sample['frames']['w'])
        self.assertEqual(describe_frame(source), ['ferry-1', 'bridge', 0, 7])
        proof = preview(self, exhibit, sample['capacities'])
        release = issue(self, exhibit, proof)
        x = ['ferry-1', 'dock', 0, 7]
        y = ['ferry-1', 'dock', 1, -3]
        w = ['ferry-1', 'bridge', 0, 7]
        expected_program = {'A': [w, x, y], 'B': [x]}
        program = describe_program(proof['rooms'])
        orders = describe_program(release['orders'])
        self.assertEqual(program, expected_program)
        self.assertEqual(orders, expected_program)
        self.assertEqual(proof['rooms']['A']['limit'], {'room': 'A', 'count': 3, 'capacity': 3, 'eligible': True})
        self.assertEqual(proof['rooms']['B']['limit'], {'room': 'B', 'count': 1, 'capacity': 1, 'eligible': True})
        a, b = release['orders']['A'], release['orders']['B']
        for order in (a, b):
            install(self, exhibit, order)
        release_query = {'release_id': release['release_id']}
        history = successful(self, exhibit, 'office', 'GET', '/releases', query=release_query)
        self.assertEqual({room: ack['order_id'] for room, ack in history['confirmations'].items()},
                         {'A': a['order_id'], 'B': b['order_id']})

        exhibit.stop('office')
        first = play_input(a, 'hear-y', sample['frames']['y'])
        delayed = exhibit.delay('A', 'POST', '/play', first)
        with self.assertRaises(ReplyLost):
            delayed.send(drop_reply=True)
        exhibit.restart('A')
        replay = successful(self, exhibit, 'A', 'POST', '/play', first)
        self.assertEqual(describe_plays([replay]), [[1, *y]])
        self.assertEqual(describe_plays([play(self, exhibit, a, 'hear-w', sample['frames']['w'])]), [[2, *w]])
        self.assertEqual(describe_plays([play(self, exhibit, b, 'hear-x', sample['frames']['x'])]), [[1, *x]])
        manifests = {'A': seal(self, exhibit, a), 'B': seal(self, exhibit, b)}
        actual_log = {room: {'last_sequence': log['last_sequence'], 'plays': describe_plays(log['receipts'])}
                      for room, log in manifests.items()}
        expected_log = {'A': {'last_sequence': 2, 'plays': [[1, *y], [2, *w]]},
                        'B': {'last_sequence': 1, 'plays': [[1, *x]]}}
        self.assertEqual(actual_log, expected_log)

        exhibit.restart('office')
        book = successful(self, exhibit, 'office', 'POST', '/close', {**release_query, 'manifests': manifests})
        exhibit.restart('office')
        original = successful(self, exhibit, 'office', 'GET', '/books', query={'book_id': book['book_id']})
        self.assertEqual(original, book)
        self.assertEqual(original['manifests'], manifests)
        coverage = {room: {'played': describe_plays(result['played']),
                           'unplayed': [describe_frame(frame) for frame in result['unplayed']]}
                    for room, result in original['coverage'].items()}
        expected_coverage = {'A': {'played': [[1, *y], [2, *w]], 'unplayed': [x]},
                             'B': {'played': [[1, *x]], 'unplayed': []}}
        self.assertEqual(coverage, expected_coverage)
        status, rejected = exhibit.request('A', 'POST', '/play', play_input(a, 'after-close', sample['frames']['x']))
        self.assertEqual((status, rejected), (409, {'error': 'room_sealed'}))
        _scenario('V1', {key: sample[key] for key in ('audio', 'drafts', 'capacities')},
                  expected_program, program, expected_program, orders,
                  ['catalog/source_read.py', 'program/preview.py', 'program/room_limits.py',
                   'issue/freeze.py', 'issue/room_orders.py'],
                  '手工按桥头一帧、渡口前两帧展开甲室，乙室只取渡口第一帧。')
        _scenario('V8', {'release_id': release['release_id'], 'issued': orders,
                         'delivered': {'A': [sample['frames']['y'], sample['frames']['w']],
                                       'B': [sample['frames']['x']]}},
                  expected_log, actual_log, expected_coverage, coverage,
                  ['room/playback.py', 'room/play_log.py', 'close/reconcile.py', 'close/coverage.py', 'close/archive.py'],
                  '按给定投递顺序手列各室首执，再从各自节目中扣除本室已播的原帧。')


if __name__ == '__main__':
    unittest.main()
