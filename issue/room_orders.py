from dataclasses import dataclass

from catalog.frames import SourceFrame
from protocol import array, decode, encode, numbered_id, record, room_name, text


@dataclass(frozen=True)
class RoomOrder:
    order_id: str
    release_id: str
    room: str
    program: tuple[SourceFrame, ...]


def init_room_orders(db):
    db.execute('''CREATE TABLE IF NOT EXISTS room_orders (
        order_id TEXT PRIMARY KEY NOT NULL,
        release INTEGER NOT NULL,
        release_kind TEXT NOT NULL DEFAULT 'r' CHECK (release_kind IN ('r', 's')),
        room TEXT NOT NULL,
        program TEXT NOT NULL,
        UNIQUE (release, release_kind, room)
    )''')


def make_room_orders(release_id, preview):
    return tuple(RoomOrder(f'{release_id}-{room.room}', release_id, room.room, room.program)
                 for room in preview.rooms)


def _release_number(release_id):
    for prefix in ('r', 's'):
        number = numbered_id(release_id, prefix)
        if number is not None:
            return number, prefix
    raise ValueError(f'unknown release id: {release_id}')


def insert_room_orders(db, orders):
    db.executemany('INSERT INTO room_orders VALUES (?, ?, ?, ?, ?)',
                   ((order.order_id, *_release_number(order.release_id), order.room,
                     encode(room_order_to_payload(order)['program'])) for order in orders))


def read_room_order(db, order_id):
    row = db.execute('SELECT release, release_kind, room, program FROM room_orders WHERE order_id = ?',
                     (order_id,)).fetchone()
    if row is None:
        return None
    release, kind, room, program = row
    return RoomOrder(order_id, f'{kind}{release}', room,
                     tuple(SourceFrame.from_payload(frame) for frame in decode(program)))


def room_order_to_payload(order):
    return {'order_id': order.order_id, 'release_id': order.release_id, 'room': order.room,
            'program': [frame.to_payload() for frame in order.program]}


def room_order_from_payload(payload):
    record(payload, 'order_id', 'release_id', 'room', 'program')
    return RoomOrder(text(payload['order_id']), text(payload['release_id']), room_name(payload['room']),
                     tuple(SourceFrame.from_payload(frame) for frame in array(payload['program'])))
