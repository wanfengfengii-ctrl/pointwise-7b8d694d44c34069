from dataclasses import dataclass

from issue.room_orders import insert_room_orders, make_room_orders
from program.preview_records import PreviewRecord, get_preview_record
from protocol import ROOMS, Problem, atomic, numbered_id


@dataclass(frozen=True)
class FrozenRelease:
    release_id: str
    preview: PreviewRecord


def init_releases(db):
    db.execute('''CREATE TABLE IF NOT EXISTS releases (
        id INTEGER PRIMARY KEY,
        preview INTEGER NOT NULL REFERENCES previews(id)
    )''')


def issue_release(db, preview_id):
    with atomic(db):
        preview = get_preview_record(db, preview_id)
        if preview is None:
            raise Problem(404, 'unknown_preview')
        if tuple(room.room for room in preview.rooms) != ROOMS:
            raise Problem(409, 'incomplete_preview')
        over = [room.room for room in preview.rooms if not room.limit.eligible]
        if over:
            raise Problem(409, 'over_capacity', rooms=over)
        cursor = db.execute('INSERT INTO releases(preview) VALUES (?)', (numbered_id(preview_id, 'p'),))
        release = FrozenRelease(f'r{cursor.lastrowid}', preview)
        orders = make_room_orders(release.release_id, preview)
        insert_room_orders(db, orders)
        return release, orders
