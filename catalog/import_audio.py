from catalog.frames import init_frames, insert_track_frames, list_frame_range
from catalog.tracks import Track, init_tracks, insert_track, list_tracks
from catalog.versions import get_audio_version, init_versions, insert_audio_version
from protocol import Problem, array, atomic, integer, text


def init_catalog(db):
    init_versions(db)
    init_tracks(db)
    init_frames(db)


def _validate_tracks(tracks):
    if not isinstance(tracks, dict) or not tracks:
        raise Problem(400, 'empty_recording')
    validated = {}
    for name, samples in tracks.items():
        text(name)
        if not array(samples):
            raise Problem(400, 'empty_track', track=name)
        validated[name] = tuple(integer(sample) for sample in samples)
    return validated


def import_audio(db, version, tracks):
    version = text(version)
    samples_by_track = _validate_tracks(tracks)
    with atomic(db):
        registered = get_audio_version(db, version)
        if registered is not None:
            existing = {}
            for track in list_tracks(db, version):
                frames = list_frame_range(db, version, track.track, 0, track.length)
                if len(frames) != track.length:
                    raise Problem(409, 'missing_source_frames', track=track.track)
                existing[track.track] = tuple(frame.sample for frame in frames)
            if existing != samples_by_track:
                raise Problem(409, 'version_conflict')
        else:
            registered = insert_audio_version(db, version)
            for name, samples in samples_by_track.items():
                track = Track(version, name, len(samples))
                insert_track(db, track)
                insert_track_frames(db, track, samples)
        return {'version': registered.version,
                'tracks': {track.track: track.length for track in list_tracks(db, version)}}
