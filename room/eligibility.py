from room.loading import get_room_load
from protocol import Problem


def require_first_play_permission(db, order_id, ref):
    load = get_room_load(db, order_id)
    if load is None:
        raise Problem(404, 'not_loaded')
    if load.sealed:
        raise Problem(409, 'room_sealed')
    for frame in load.order.program:
        if frame.ref == ref:
            return frame
    raise Problem(409, 'frame_not_permitted')
