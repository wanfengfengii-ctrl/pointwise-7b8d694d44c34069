from dataclasses import dataclass

from catalog.frames import SourceFrame
from protocol import Problem, array, atomic, decode, encode, record, text


@dataclass(frozen=True)
class RoomReplacement:
    order_id: str
    change_id: str
    frames: tuple[SourceFrame, ...]
    status: str

    def frame_refs(self):
        return {frame.ref for frame in self.frames}

    def source_for(self, ref):
        for frame in self.frames:
            if frame.ref == ref:
                return frame
        return None

    def to_payload(self):
        return {'order_id': self.order_id, 'change_id': self.change_id,
                'frames': [frame.to_payload() for frame in self.frames], 'status': self.status}

    @classmethod
    def from_payload(cls, payload):
        record(payload, 'order_id', 'change_id', 'frames', 'status')
        status = text(payload['status'])
        if status not in ('pending', 'applied', 'rejected'):
            raise Problem(400, 'invalid_status')
        return cls(text(payload['order_id']), text(payload['change_id']),
                   tuple(SourceFrame.from_payload(item) for item in array(payload['frames'])), status)


def init_room_replacements(db):
    db.execute('''CREATE TABLE IF NOT EXISTS room_replacements (
        order_id TEXT PRIMARY KEY NOT NULL REFERENCES room_loads(order_id),
        change_id TEXT NOT NULL,
        frames TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('pending', 'applied', 'rejected'))
    )''')


def get_room_replacement(db, order_id):
    row = db.execute('SELECT change_id, frames, status FROM room_replacements WHERE order_id = ?',
                     (order_id,)).fetchone()
    if row is None:
        return None
    change_id, frames, status = row
    return RoomReplacement(order_id, change_id,
                           tuple(SourceFrame.from_payload(item) for item in decode(frames)), status)


def save_room_replacement(db, replacement):
    with atomic(db):
        existing = get_room_replacement(db, replacement.order_id)
        if existing is not None and existing.change_id != replacement.change_id:
            raise Problem(409, 'replacement_conflict')
        db.execute('''INSERT INTO room_replacements(order_id, change_id, frames, status) VALUES (?, ?, ?, ?)
            ON CONFLICT(order_id) DO UPDATE SET frames = excluded.frames, status = excluded.status''',
                   (replacement.order_id, replacement.change_id,
                    encode([frame.to_payload() for frame in replacement.frames]), replacement.status))
    return replacement
