from room.loading import get_room_load
from room.replacements import get_room_replacement
from protocol import Problem


def _permitted_source_frame(load, ref):
    for frame in load.order.program:
        if frame.ref == ref:
            return frame
    return None


def require_play_permission(db, order_id, ref, change_id):
    """按本室有效许可裁决一次播放，返回带冻结样值的原帧。

    换单被退回（rejected）时旧许可继续有效，等同无换单。
    待核（pending）或生效（applied）期间，原单仅放行新旧共有帧；
    仅属旧许可且拟退下的帧在待核时暂缓，生效后拒绝。
    新许可凭据只在生效后、且帧属新许可时可用；新帧样值取自换单冻结记录。
    """
    load = get_room_load(db, order_id)
    if load is None:
        raise Problem(404, 'not_loaded')
    if load.sealed:
        raise Problem(409, 'room_sealed')
    source = _permitted_source_frame(load, ref)
    replacement = get_room_replacement(db, order_id)
    active = replacement if replacement is not None and replacement.status != 'rejected' else None
    if change_id is not None:
        if replacement is None or replacement.change_id != change_id:
            raise Problem(409, 'change_not_accepted')
        if replacement.status != 'applied':
            raise Problem(409, 'change_not_effective')
        new_source = replacement.source_for(ref)
        if new_source is None:
            raise Problem(409, 'frame_not_permitted')
        return new_source
    if active is None:
        if source is None:
            raise Problem(409, 'frame_not_permitted')
        return source
    if ref in active.frame_refs():
        # 新旧共有帧：原单始终可首播，待核期间也不中断，样值以原单冻结为准。
        if source is None:
            raise Problem(409, 'frame_not_permitted')
        return source
    if active.status == 'pending':
        # 仅属旧许可且拟退下：待核期间暂缓，不出声、不占序号。
        raise Problem(409, 'frame_held_pending')
    raise Problem(409, 'frame_not_permitted')
