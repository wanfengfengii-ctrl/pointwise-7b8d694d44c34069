from issue.freeze import FrozenRelease
from issue.room_orders import read_room_order
from program.preview_records import get_preview_record
from protocol import Problem, numbered_id


def get_release(db, release_id):
    row = db.execute('SELECT preview FROM releases WHERE id = ?', (numbered_id(release_id, 'r'),)).fetchone()
    if row is None:
        raise Problem(404, 'unknown_release')
    return FrozenRelease(release_id, get_preview_record(db, f'p{row[0]}'))


def get_issued_room_order(db, order_id):
    order = read_room_order(db, order_id)
    if order is None:
        raise Problem(404, 'unknown_order')
    return order


def get_release_orders(db, release_id):
    get_release(db, release_id)
    rows = db.execute('SELECT room, order_id FROM room_orders WHERE release = ? ORDER BY room',
                      (numbered_id(release_id, 'r'),)).fetchall()
    return {room: get_issued_room_order(db, order_id) for room, order_id in rows}
