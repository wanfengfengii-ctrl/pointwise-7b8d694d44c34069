from dataclasses import dataclass

from issue.history import get_issued_room_order
from protocol import Problem, atomic, numbered_id, record, room_name, text


@dataclass(frozen=True)
class LoadConfirmation:
    release_id: str
    room: str
    order_id: str

    def to_payload(self):
        return {'release_id': self.release_id, 'room': self.room, 'order_id': self.order_id}

    @classmethod
    def from_payload(cls, payload):
        record(payload, 'release_id', 'room', 'order_id')
        return cls(text(payload['release_id']), room_name(payload['room']), text(payload['order_id']))


def init_load_confirmations(db):
    db.execute('''CREATE TABLE IF NOT EXISTS load_confirmations (
        order_id TEXT PRIMARY KEY NOT NULL REFERENCES room_orders(order_id)
    )''')


def record_load_confirmation(db, confirmation):
    with atomic(db):
        order = get_issued_room_order(db, confirmation.order_id)
        if (order.release_id, order.room) != (confirmation.release_id, confirmation.room):
            raise Problem(409, 'load_confirmation_mismatch')
        db.execute('INSERT INTO load_confirmations VALUES (?) ON CONFLICT(order_id) DO NOTHING',
                   (order.order_id,))
    return confirmation


def list_load_confirmations(db, release_id):
    rows = db.execute('''SELECT o.room, o.order_id FROM load_confirmations AS c
        JOIN room_orders AS o ON c.order_id = o.order_id WHERE o.release = ? ORDER BY o.room''',
                      (numbered_id(release_id, 'r'),))
    return {room: LoadConfirmation(release_id, room, order_id) for room, order_id in rows}
