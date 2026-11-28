from dataclasses import dataclass

from issue.room_orders import RoomOrder, room_order_from_payload, room_order_to_payload
from protocol import Problem, atomic, decode, encode, room_name


@dataclass(frozen=True)
class RoomLoad:
    order: RoomOrder
    sealed: bool


def init_room_loads(db, room):
    room_name(room)
    db.execute('''CREATE TABLE IF NOT EXISTS room_identity (
        singleton INTEGER PRIMARY KEY CHECK (singleton = 1), room TEXT NOT NULL
    )''')
    db.execute('INSERT INTO room_identity VALUES (1, ?) ON CONFLICT(singleton) DO NOTHING', (room,))
    bound_room, = db.execute('SELECT room FROM room_identity WHERE singleton = 1').fetchone()
    if bound_room != room:
        raise Problem(409, 'room_database_mismatch')
    db.execute('''CREATE TABLE IF NOT EXISTS room_loads (
        order_id TEXT PRIMARY KEY NOT NULL,
        payload TEXT NOT NULL,
        sealed INTEGER NOT NULL DEFAULT 0 CHECK (sealed IN (0, 1))
    )''')


def get_room_load(db, order_id):
    row = db.execute('SELECT payload, sealed FROM room_loads WHERE order_id = ?', (order_id,)).fetchone()
    if row is None:
        return None
    return RoomLoad(room_order_from_payload(decode(row[0])), bool(row[1]))


def _require_same_order(submitted, original):
    if submitted != original:
        raise Problem(409, 'order_mismatch')


def load_room_order(db, room, order, fetch_issued_order):
    if order.room != room:
        raise Problem(409, 'wrong_room')
    existing = get_room_load(db, order.order_id)
    if existing is not None:
        _require_same_order(order, existing.order)
        return existing
    original = fetch_issued_order(order.order_id)
    _require_same_order(order, original)
    with atomic(db):
        existing = get_room_load(db, order.order_id)
        if existing is not None:
            _require_same_order(order, existing.order)
            return existing
        db.execute('INSERT INTO room_loads(order_id, payload) VALUES (?, ?)',
                   (original.order_id, encode(room_order_to_payload(original))))
        return RoomLoad(original, False)


def seal_room_load(db, order_id):
    cursor = db.execute('UPDATE room_loads SET sealed = 1 WHERE order_id = ?', (order_id,))
    if cursor.rowcount != 1:
        raise Problem(404, 'not_loaded')
