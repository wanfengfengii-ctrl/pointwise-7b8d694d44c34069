from catalog.frames import get_frame, list_frame_range
from catalog.tracks import get_track
from protocol import Problem


def _require_window(db, version, track, start, end):
    source = get_track(db, version, track)
    if source is None:
        raise Problem(404, 'unknown_track', version=version, track=track)
    if not 0 <= start < end <= source.length:
        raise Problem(400, 'invalid_window', track=track, length=source.length)


def read_source_frame(db, ref):
    _require_window(db, ref.version, ref.track, ref.position, ref.position + 1)
    frame = get_frame(db, ref)
    if frame is None:
        raise Problem(409, 'missing_source_frames', track=ref.track)
    return frame


def read_source_window(db, version, track, start, end):
    _require_window(db, version, track, start, end)
    frames = list_frame_range(db, version, track, start, end)
    if len(frames) != end - start:
        raise Problem(409, 'missing_source_frames', track=track)
    return frames
