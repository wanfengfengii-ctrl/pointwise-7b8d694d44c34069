from dataclasses import dataclass

from catalog.frames import FrameRef, get_frame
from catalog.versions import get_audio_version
from issue.room_orders import RoomOrder, insert_room_orders, read_room_order
from protocol import ROOMS, Problem, atomic, array, decode, encode, numbered_id, text


@dataclass(frozen=True)
class SharedRelease:
    release_id: str
    version: str
    capacity: int
    permissions: dict[str, tuple[FrameRef, ...]]


def init_shared_releases(db):
    db.execute('''CREATE TABLE IF NOT EXISTS shared_releases (
        id INTEGER PRIMARY KEY,
        version TEXT NOT NULL REFERENCES audio_versions(version),
        capacity INTEGER NOT NULL CHECK (capacity >= 0),
        permissions TEXT NOT NULL
    )''')


def frame_ref_from_payload(payload):
    # 原帧引用只含身份三字段；样值由馆务按冻结录音补全。
    return FrameRef.from_payload(payload)


def _resolve_frames(db, version, refs):
    frames = []
    seen = set()
    for ref in refs:
        if ref in seen:
            continue
        seen.add(ref)
        source = get_frame(db, ref)
        if source is None or ref.version != version:
            raise Problem(400, 'unknown_frame', frame=ref.to_payload())
        frames.append(source)
    return tuple(frames)


def create_shared_release(db, version, capacity, permissions):
    version = text(version)
    if type(capacity) is not int or capacity < 0:
        raise Problem(400, 'invalid_integer')
    if not isinstance(permissions, dict) or set(permissions) != set(ROOMS):
        raise Problem(400, 'invalid_fields', fields=list(ROOMS))
    refs = {}
    for room in ROOMS:
        refs[room] = tuple(frame_ref_from_payload(item) for item in array(permissions[room]))
    with atomic(db):
        if get_audio_version(db, version) is None:
            raise Problem(400, 'unknown_version', version=version)
        programs = {room: _resolve_frames(db, version, refs[room]) for room in ROOMS}
        union = {frame.ref for room in ROOMS for frame in programs[room]}
        if len(union) > capacity:
            raise Problem(409, 'over_capacity', count=len(union), capacity=capacity)
        cursor = db.execute('INSERT INTO shared_releases(version, capacity, permissions) VALUES (?, ?, ?)',
                            (version, capacity,
                             encode({room: [ref.to_payload() for ref in refs[room]] for room in ROOMS})))
        release_id = f's{cursor.lastrowid}'
        orders = tuple(RoomOrder(f'{release_id}-{room}', release_id, room, programs[room]) for room in ROOMS)
        insert_room_orders(db, orders)
        return SharedRelease(release_id, version, capacity, refs), orders


def get_shared_release(db, release_id):
    row = db.execute('SELECT version, capacity, permissions FROM shared_releases WHERE id = ?',
                     (numbered_id(release_id, 's'),)).fetchone()
    if row is None:
        return None
    version, capacity, stored = row
    permissions = {room: tuple(FrameRef.from_payload(item) for item in values)
                   for room, values in decode(stored).items()}
    return SharedRelease(release_id, version, capacity, permissions)


def require_shared_release(db, release_id):
    release = get_shared_release(db, release_id)
    if release is None:
        raise Problem(404, 'unknown_release')
    return release


def init_shared_replacements(db):
    db.execute('''CREATE TABLE IF NOT EXISTS shared_replacements (
        change_id TEXT PRIMARY KEY NOT NULL,
        release INTEGER NOT NULL REFERENCES shared_releases(id),
        frames TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('pending', 'applied', 'rejected')),
        UNIQUE (release)
    )''')


@dataclass(frozen=True)
class Replacement:
    release_id: str
    change_id: str
    frames: tuple[FrameRef, ...]
    status: str

    def to_payload(self):
        return {'release_id': self.release_id, 'change_id': self.change_id, 'status': self.status}


def _read_replacement(row):
    change_id, release, frames, status = row
    return Replacement(f's{release}', change_id,
                       tuple(FrameRef.from_payload(item) for item in decode(frames)), status)


def get_replacement(db, change_id):
    row = db.execute('''SELECT change_id, release, frames, status FROM shared_replacements
        WHERE change_id = ?''', (change_id,)).fetchone()
    return _read_replacement(row) if row is not None else None


def list_replacement_for_release(db, release_id):
    row = db.execute('''SELECT change_id, release, frames, status FROM shared_replacements
        WHERE release = ?''', (numbered_id(release_id, 's'),)).fetchone()
    return _read_replacement(row) if row is not None else None


def get_release_orders(db, release_id):
    rows = db.execute('SELECT room, order_id FROM room_orders WHERE order_id LIKE ? ORDER BY room',
                      (f'{release_id}-%',)).fetchall()
    return {room: read_room_order(db, order_id) for room, order_id in rows}


def _same_params(replacement, release_id, frames):
    return replacement.release_id == release_id and replacement.frames == tuple(frames)


def decide_replacement(db, release_id, change_id, frames, played_a, *, can_reach_room_a):
    """登记并裁决换单。played_a 为甲室已实播原帧身份集合；链路不可达时保持待核。

    返回 (Replacement, decided_now)。终局同号同参复领原结论，不重复裁决。
    """
    release = require_shared_release(db, release_id)
    with atomic(db):
        existing = get_replacement(db, change_id)
        if existing is not None:
            if not _same_params(existing, release_id, frames):
                raise Problem(409, 'replacement_conflict')
            if existing.status != 'pending':
                return existing, False
            candidate = existing
        else:
            if list_replacement_for_release(db, release_id) is not None:
                raise Problem(409, 'replacement_already_exists')
            db.execute('INSERT INTO shared_replacements(change_id, release, frames, status) VALUES (?, ?, ?, ?)',
                       (change_id, numbered_id(release_id, 's'),
                        encode([ref.to_payload() for ref in frames]), 'pending'))
            candidate = Replacement(release_id, change_id, tuple(frames), 'pending')
        if not can_reach_room_a:
            return candidate, False
        remaining_b = {frame.ref for frame in get_release_orders(db, release_id)['B'].program}
        counted = set(played_a) | remaining_b | set(frames)
        status = 'rejected' if len(counted) > release.capacity else 'applied'
        db.execute('UPDATE shared_replacements SET status = ? WHERE change_id = ?', (status, change_id))
        return Replacement(release_id, change_id, tuple(frames), status), True


def mark_replacement_pending(db, change_id):
    """终局推送未能确认送达时，馆务回退为待核，等待同号续办。"""
    with atomic(db):
        db.execute("UPDATE shared_replacements SET status = 'pending' WHERE change_id = ?", (change_id,))
