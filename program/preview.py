from program.drafts import get_draft_rooms
from program.preview_records import RoomPreview, save_preview_record
from program.room_limits import evaluate_room_limit
from program.segments import expand_segment
from protocol import ROOMS, Problem, atomic, integer, record, text


def build_preview(db, draft_id, capacities):
    text(draft_id)
    record(capacities, *ROOMS)
    for capacity in capacities.values():
        integer(capacity, 0)
    with atomic(db):
        draft = get_draft_rooms(db, draft_id)
        missing = [room for room in ROOMS if room not in draft]
        if missing:
            raise Problem(409, 'missing_draft_rooms', missing=missing)
        previews = []
        for room in ROOMS:
            segments = draft[room].segments
            program = tuple(frame for segment in segments for frame in expand_segment(db, segment))
            limit = evaluate_room_limit(room, program, capacities[room])
            previews.append(RoomPreview(room, segments, program, limit))
        return save_preview_record(db, draft_id, previews)
