from dataclasses import dataclass

from catalog.frames import SourceFrame
from program.room_limits import RoomLimitResult
from program.segments import SegmentWindow
from protocol import decode, encode, numbered_id


@dataclass(frozen=True)
class RoomPreview:
    room: str
    segments: tuple[SegmentWindow, ...]
    program: tuple[SourceFrame, ...]
    limit: RoomLimitResult

    def to_payload(self):
        return {'segments': [segment.to_payload() for segment in self.segments],
                'program': [frame.to_payload() for frame in self.program],
                'limit': self.limit.to_payload()}

    @classmethod
    def from_stored(cls, room, value):
        limit = value['limit']
        return cls(room, tuple(SegmentWindow.from_payload(segment) for segment in value['segments']),
                   tuple(SourceFrame.from_payload(frame) for frame in value['program']),
                   RoomLimitResult(room, limit['count'], limit['capacity']))


@dataclass(frozen=True)
class PreviewRecord:
    preview_id: str
    draft_id: str
    rooms: tuple[RoomPreview, ...]

    def to_payload(self):
        return {'preview_id': self.preview_id, 'draft_id': self.draft_id,
                'rooms': {room.room: room.to_payload() for room in self.rooms}}


def init_preview_records(db):
    db.execute('''CREATE TABLE IF NOT EXISTS previews (
        id INTEGER PRIMARY KEY,
        draft_id TEXT NOT NULL,
        rooms TEXT NOT NULL
    )''')


def save_preview_record(db, draft_id, rooms):
    rooms = tuple(rooms)
    payload = {room.room: room.to_payload() for room in rooms}
    cursor = db.execute('INSERT INTO previews(draft_id, rooms) VALUES (?, ?)', (draft_id, encode(payload)))
    return PreviewRecord(f'p{cursor.lastrowid}', draft_id, rooms)


def get_preview_record(db, preview_id):
    row = db.execute('SELECT draft_id, rooms FROM previews WHERE id = ?',
                     (numbered_id(preview_id, 'p'),)).fetchone()
    if row is None:
        return None
    draft_id, stored = row
    rooms = tuple(RoomPreview.from_stored(room, value) for room, value in decode(stored).items())
    return PreviewRecord(preview_id, draft_id, rooms)
