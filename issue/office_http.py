import argparse
from http.client import HTTPException
from http.server import ThreadingHTTPServer

from catalog.frames import FrameRef
from catalog.import_audio import import_audio, init_catalog
from catalog.source_read import read_source_frame
from close.archive import get_book, init_close_archive
from close.intake import close_release
from issue.freeze import init_releases, issue_release
from issue.shared import (Replacement, decide_replacement, frame_ref_from_payload, get_replacement,
                          get_shared_release, init_shared_releases, init_shared_replacements,
                          create_shared_release)
from issue.history import get_issued_room_order, get_release, get_release_orders
from issue.load_confirm import (LoadConfirmation, init_load_confirmations, list_load_confirmations,
                                record_load_confirmation)
from issue.room_orders import init_room_orders, room_order_to_payload
from program.drafts import init_drafts, save_room_draft
from program.preview import build_preview
from program.preview_records import get_preview_record, init_preview_records
from program.segments import SegmentWindow
from protocol import LOOPBACK, JsonHandler, Problem, array, atomic, database, decode, exchange, record, text


def _release_payload(release, orders, confirmations):
    return {'release_id': release.release_id, 'preview': release.preview.to_payload(),
            'orders': {order.room: room_order_to_payload(order) for order in orders},
            'confirmations': {room: result.to_payload() for room, result in confirmations.items()}}


class OfficeHandler(JsonHandler):
    def _room_a_call(self, method, path, payload):
        port = self.server.room_a_port
        if port is None:
            raise Problem(503, 'room_a_unavailable')
        try:
            status, raw = exchange(port, method, path, payload)
        except (OSError, HTTPException) as exc:
            # 透明转发端在读到真实响应后扣掉回包时，连接已完成送达但客户端读不到应答。
            # 这种“已送达、失回包”以 delivered=True 上抛，由调用方按已送达处理。
            raise Problem(503, 'room_a_reply_lost', delivered=True) from exc
        try:
            response = decode(raw)
        except Problem as exc:
            raise Problem(503, 'room_a_unavailable') from exc
        if status != 200:
            if status >= 500:
                raise Problem(503, 'room_a_unavailable')
            raise Problem(status, response['error'])
        return response

    def _shared_release_payload(self, release, orders):
        return {'release_id': release.release_id,
                'orders': {order.room: room_order_to_payload(order) for order in orders}}

    def _create_shared_release(self, db, data):
        record(data, 'version', 'capacity', 'permissions')
        release, orders = create_shared_release(db, text(data['version']), data['capacity'], data['permissions'])
        return self._shared_release_payload(release, orders)

    def _both_rooms_confirmed(self, db, release_id):
        confirmations = list_load_confirmations(db, release_id)
        return set(confirmations) == set(('A', 'B'))

    def _room_a_played(self, db, order_id):
        response = self._room_a_call('POST', '/internal/play-status', {'order_id': order_id})
        record(response, 'order_id', 'played')
        if text(response['order_id']) != order_id:
            raise Problem(503, 'room_a_unavailable')
        return tuple(FrameRef.from_payload(item) for item in array(response['played']))

    def _push_replacement(self, db, order_id, replacement):
        from catalog.frames import get_frame
        frames = []
        for ref in replacement.frames:
            source = get_frame(db, ref)
            if source is None:
                raise Problem(400, 'unknown_frame', frame=ref.to_payload())
            frames.append(source.to_payload())
        payload = {'order_id': order_id, 'change_id': replacement.change_id,
                   'frames': frames, 'status': replacement.status}
        return self._room_a_call('POST', '/internal/replacements', payload)

    def _create_replacement(self, db, data):
        record(data, 'release_id', 'change_id', 'frames')
        release_id = text(data['release_id'])
        change_id = text(data['change_id'])
        release = get_shared_release(db, release_id)
        if release is None:
            # 普通发行不受理换单；未知发行同样 409（输入外的实办拒绝惯例）。
            raise Problem(409, 'replacement_not_supported')
        frames = tuple(frame_ref_from_payload(item) for item in array(data['frames']))
        # 输入检查先行：错版或未知帧按 400 退回，不占用办理资格。
        for ref in frames:
            if ref.version != release.version:
                raise Problem(400, 'unknown_frame', frame=ref.to_payload())
        if not self._both_rooms_confirmed(db, release_id):
            raise Problem(409, 'rooms_not_confirmed')
        order_a = get_release_orders(db, release_id)['A']
        try:
            played_a = self._room_a_played(db, order_a.order_id)
            reachable = True
        except Problem as exc:
            if exc.status != 503 or not exc.payload.get('delivered'):
                # 无法取得甲室已播材料（连接失败或失回包致材料不可信）：登记待核后返回。
                replacement, _ = decide_replacement(db, release_id, change_id, frames, (),
                                                    can_reach_room_a=False)
                self._try_push_replacement(db, order_a.order_id, replacement)
                return replacement.to_payload()
            played_a, reachable = (), False
        replacement, decided = decide_replacement(db, release_id, change_id, frames, played_a,
                                                  can_reach_room_a=reachable)
        if not decided:
            # 裁决材料不足：尝试把待核状态送达甲室，送达与否馆务都显示待核。
            self._try_push_replacement(db, order_a.order_id, replacement)
            return replacement.to_payload()
        try:
            self._push_replacement(db, order_a.order_id, replacement)
        except Problem as exc:
            if exc.status == 503 and exc.payload.get('delivered'):
                # 甲室已收到终局、仅回包被扣：馆务维持裁决结果。
                return replacement.to_payload()
            if exc.status != 503:
                raise
            # 连接失败、送达未确认：回退待核，凭同号同参续办重推。
            from issue.shared import mark_replacement_pending
            mark_replacement_pending(db, change_id)
            return Replacement(release_id, change_id, replacement.frames, 'pending').to_payload()
        return replacement.to_payload()

    def _try_push_replacement(self, db, order_id, replacement):
        try:
            self._push_replacement(db, order_id, replacement)
        except Problem as exc:
            if exc.status == 503:
                return
            raise

    def _get_replacement(self, db, data):
        record(data, 'change_id')
        replacement = get_replacement(db, text(data['change_id']))
        if replacement is None:
            raise Problem(404, 'unknown_replacement')
        return replacement.to_payload()

    def dispatch(self, method, path, data):
        with database(self.server.database_path) as db:
            match method, path:
                case 'POST', '/recordings':
                    record(data, 'version', 'tracks')
                    return import_audio(db, data['version'], data['tracks'])
                case 'POST', '/source/frame':
                    return read_source_frame(db, FrameRef.from_payload(data)).to_payload()
                case 'POST', '/drafts':
                    record(data, 'draft_id', 'room', 'segments')
                    segments = tuple(SegmentWindow.from_payload(item) for item in array(data['segments']))
                    return save_room_draft(db, data['draft_id'], data['room'], segments).to_payload()
                case 'POST', '/previews':
                    record(data, 'draft_id', 'capacities')
                    return build_preview(db, data['draft_id'], data['capacities']).to_payload()
                case 'GET', '/previews':
                    record(data, 'preview_id')
                    preview = get_preview_record(db, text(data['preview_id']))
                    if preview is None:
                        raise Problem(404, 'unknown_preview')
                    return preview.to_payload()
                case 'POST', '/releases':
                    record(data, 'preview_id')
                    release, orders = issue_release(db, text(data['preview_id']))
                    return _release_payload(release, orders, {})
                case 'GET', '/releases':
                    record(data, 'release_id')
                    release_id = text(data['release_id'])
                    release = get_release(db, release_id)
                    orders = get_release_orders(db, release_id)
                    return _release_payload(release, orders.values(), list_load_confirmations(db, release_id))
                case 'GET', '/orders':
                    record(data, 'order_id')
                    return room_order_to_payload(get_issued_room_order(db, text(data['order_id'])))
                case 'POST', '/shared-releases':
                    return self._create_shared_release(db, data)
                case 'POST', '/replacements':
                    return self._create_replacement(db, data)
                case 'GET', '/replacements':
                    return self._get_replacement(db, data)
                case 'POST', '/internal/load-confirmations':
                    result = record_load_confirmation(db, LoadConfirmation.from_payload(data))
                    return result.to_payload()
                case 'POST', '/close':
                    record(data, 'release_id', 'manifests')
                    return close_release(db, text(data['release_id']), data['manifests']).to_payload()
                case 'GET', '/books':
                    record(data, 'book_id')
                    book = get_book(db, text(data['book_id']))
                    if book is None:
                        raise Problem(404, 'unknown_book')
                    return book.to_payload()
        raise Problem(404, 'unknown_route')


def serve_office(db_path, port=0, *, room_a_port=None):
    with database(db_path) as db, atomic(db):
        init_catalog(db)
        init_drafts(db)
        init_preview_records(db)
        init_releases(db)
        init_room_orders(db)
        init_load_confirmations(db)
        init_close_archive(db)
        init_shared_releases(db)
        init_shared_replacements(db)
    server = ThreadingHTTPServer((LOOPBACK, port), OfficeHandler)
    server.database_path = db_path
    server.room_a_port = room_a_port
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description='青石渡巡展馆务')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', required=True, type=int)
    parser.add_argument('--room-a-port', type=int)
    args = parser.parse_args(argv)
    with serve_office(args.db, args.port, room_a_port=args.room_a_port) as server:
        print(f'office {LOOPBACK}:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
