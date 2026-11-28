from issue.freeze import FrozenRelease
from issue.room_orders import read_room_order
from issue.shared import get_shared_release
from program.preview_records import get_preview_record
from protocol import Problem


def get_release(db, release_id):
    shared = get_shared_release(db, release_id)
    if shared is not None:
        return shared
    row = db.execute('SELECT preview FROM releases WHERE id = ?',
                     (_release_row_id(release_id),)).fetchone()
    if row is None:
        raise Problem(404, 'unknown_release')
    return FrozenRelease(release_id, get_preview_record(db, f'p{row[0]}'))


def _release_row_id(release_id):
    from protocol import numbered_id
    number = numbered_id(release_id, 'r')
    if number is None:
        raise Problem(404, 'unknown_release')
    return number


def get_issued_room_order(db, order_id):
    order = read_room_order(db, order_id)
    if order is None:
        raise Problem(404, 'unknown_order')
    return order


def get_release_orders(db, release_id):
    get_release(db, release_id)
    rows = db.execute('SELECT room, order_id FROM room_orders WHERE order_id LIKE ? ORDER BY room',
                      (f'{release_id}-%',)).fetchall()
    return {room: get_issued_room_order(db, order_id) for room, order_id in rows}
