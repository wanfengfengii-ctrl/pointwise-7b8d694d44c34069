from dataclasses import dataclass

from program.segments import SegmentWindow, validate_segment
from protocol import atomic, decode, encode, room_name, text


@dataclass(frozen=True)
class DraftRoom:
    draft_id: str
    room: str
    segments: tuple[SegmentWindow, ...]

    def to_payload(self):
        return {'draft_id': self.draft_id, 'room': self.room,
                'segments': [segment.to_payload() for segment in self.segments]}


def init_drafts(db):
    db.execute('''CREATE TABLE IF NOT EXISTS room_drafts (
        draft_id TEXT NOT NULL,
        room TEXT NOT NULL,
        segments TEXT NOT NULL,
        PRIMARY KEY (draft_id, room)
    )''')


def save_room_draft(db, draft_id, room, segments):
    draft = DraftRoom(text(draft_id), room_name(room), tuple(segments))
    with atomic(db):
        for segment in draft.segments:
            validate_segment(db, segment)
        db.execute('''INSERT INTO room_drafts VALUES (?, ?, ?)
            ON CONFLICT(draft_id, room) DO UPDATE SET segments = excluded.segments''',
                   (draft_id, room, encode(draft.to_payload()['segments'])))
    return draft


def get_draft_rooms(db, draft_id):
    rows = db.execute('SELECT room, segments FROM room_drafts WHERE draft_id = ? ORDER BY room', (draft_id,))
    return {room: DraftRoom(draft_id, room, tuple(SegmentWindow.from_payload(segment)
                                                 for segment in decode(segments)))
            for room, segments in rows}
