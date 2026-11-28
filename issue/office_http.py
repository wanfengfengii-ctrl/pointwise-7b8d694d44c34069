import argparse
from http.server import ThreadingHTTPServer

from catalog.frames import FrameRef
from catalog.import_audio import import_audio, init_catalog
from catalog.source_read import read_source_frame
from close.archive import get_book, init_close_archive
from close.intake import close_release
from issue.freeze import init_releases, issue_release
from issue.history import get_issued_room_order, get_release, get_release_orders
from issue.load_confirm import (LoadConfirmation, init_load_confirmations, list_load_confirmations,
                                record_load_confirmation)
from issue.room_orders import init_room_orders, room_order_to_payload
from program.drafts import init_drafts, save_room_draft
from program.preview import build_preview
from program.preview_records import get_preview_record, init_preview_records
from program.segments import SegmentWindow
from protocol import LOOPBACK, JsonHandler, Problem, array, atomic, database, record, text


def _release_payload(release, orders, confirmations):
    return {'release_id': release.release_id, 'preview': release.preview.to_payload(),
            'orders': {order.room: room_order_to_payload(order) for order in orders},
            'confirmations': {room: result.to_payload() for room, result in confirmations.items()}}


class OfficeHandler(JsonHandler):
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


def serve_office(db_path, port=0):
    with database(db_path) as db, atomic(db):
        init_catalog(db)
        init_drafts(db)
        init_preview_records(db)
        init_releases(db)
        init_room_orders(db)
        init_load_confirmations(db)
        init_close_archive(db)
    server = ThreadingHTTPServer((LOOPBACK, port), OfficeHandler)
    server.database_path = db_path
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description='青石渡巡展馆务')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', required=True, type=int)
    args = parser.parse_args(argv)
    with serve_office(args.db, args.port) as server:
        print(f'office {LOOPBACK}:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
