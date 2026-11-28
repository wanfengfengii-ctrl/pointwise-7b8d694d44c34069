import argparse
from http.client import HTTPException
from http.server import ThreadingHTTPServer
from urllib.parse import urlencode

from catalog.frames import FrameRef
from issue.load_confirm import LoadConfirmation
from issue.room_orders import room_order_from_payload
from room.loading import get_room_load, init_room_loads, load_room_order
from room.play_log import freeze_room_log, init_room_logs, manifest_to_payload
from room.playback import submit_play
from room.receipts import get_receipt, init_receipts, list_played_refs
from room.replacements import RoomReplacement, init_room_replacements, save_room_replacement
from protocol import (LOOPBACK, ROOMS, JsonHandler, Problem, atomic, database, decode, exchange,
                      record, record_optional, room_name, text)


class RoomHandler(JsonHandler):
    def _office_call(self, method, path, payload=None):
        try:
            status, raw = exchange(self.server.office_port, method, path, payload)
        except (OSError, HTTPException) as exc:
            raise Problem(503, 'office_unavailable') from exc
        try:
            response = decode(raw)
        except Problem as exc:
            raise Problem(503, 'office_unavailable') from exc
        if status != 200:
            if status >= 500:
                raise Problem(503, 'office_unavailable')
            raise Problem(status, response['error'])
        return response

    def _issued_order(self, order_id):
        query = urlencode({'order_id': order_id})
        return room_order_from_payload(self._office_call('GET', f'/orders?{query}'))

    def _load(self, db, data):
        record(data, 'order')
        submitted = room_order_from_payload(data['order'])
        loaded = load_room_order(db, self.server.room, submitted, self._issued_order)
        order = loaded.order
        confirmation = LoadConfirmation(order.release_id, order.room, order.order_id).to_payload()
        try:
            confirmed = self._office_call('POST', '/internal/load-confirmations', confirmation) == confirmation
        except Problem as exc:
            if exc.status != 503:
                raise
            confirmed = False
        return {**confirmation, 'office_confirmed': confirmed}

    def _require_local_order(self, db, order_id):
        load = get_room_load(db, text(order_id))
        if load is None:
            raise Problem(404, 'not_loaded')
        if load.order.room != self.server.room:
            raise Problem(409, 'wrong_room')
        return load

    def _play_status(self, db, data):
        record(data, 'order_id')
        order_id = text(data['order_id'])
        self._require_local_order(db, order_id)
        return {'order_id': order_id, 'played': [ref.to_payload() for ref in list_played_refs(db, order_id)]}

    def _replacement(self, db, data):
        replacement = RoomReplacement.from_payload(data)
        self._require_local_order(db, replacement.order_id)
        return save_room_replacement(db, replacement).to_payload()

    def dispatch(self, method, path, data):
        with database(self.server.database_path) as db:
            match method, path:
                case 'POST', '/load':
                    return self._load(db, data)
                case 'POST', '/play':
                    record_optional(data, ('order_id', 'request_id', 'frame'), ('change_id',))
                    change_id = text(data['change_id']) if 'change_id' in data else None
                    receipt = submit_play(db, text(data['order_id']), text(data['request_id']),
                                          FrameRef.from_payload(data['frame']), change_id)
                    return receipt.to_payload()
                case 'GET', '/receipt':
                    record(data, 'order_id', 'request_id')
                    return get_receipt(db, text(data['order_id']), text(data['request_id'])).to_payload()
                case 'POST', '/room-log':
                    record(data, 'order_id', 'request_id')
                    manifest = freeze_room_log(db, text(data['order_id']), text(data['request_id']))
                    return manifest_to_payload(manifest)
                case 'POST', '/internal/play-status':
                    return self._play_status(db, data)
                case 'POST', '/internal/replacements':
                    return self._replacement(db, data)
        raise Problem(404, 'unknown_route')


def serve_room(db_path, room, office_port, port=0):
    room_name(room)
    with database(db_path) as db, atomic(db):
        init_room_loads(db, room)
        init_receipts(db)
        init_room_logs(db)
        init_room_replacements(db)
    server = ThreadingHTTPServer((LOOPBACK, port), RoomHandler)
    server.database_path = db_path
    server.room = room
    server.office_port = office_port
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description='青石渡巡展试听室')
    parser.add_argument('--db', required=True)
    parser.add_argument('--room', required=True, choices=ROOMS)
    parser.add_argument('--office-port', required=True, type=int)
    parser.add_argument('--port', required=True, type=int)
    args = parser.parse_args(argv)
    with serve_room(args.db, args.room, args.office_port, args.port) as server:
        print(f'{args.room} {LOOPBACK}:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
