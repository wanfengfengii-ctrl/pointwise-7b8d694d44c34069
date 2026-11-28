from dataclasses import dataclass

from protocol import integer, record, text


@dataclass(frozen=True)
class FrameRef:
    version: str
    track: str
    position: int

    def to_payload(self):
        return {'version': self.version, 'track': self.track, 'position': self.position}

    @classmethod
    def from_payload(cls, payload):
        record(payload, 'version', 'track', 'position')
        return cls(text(payload['version']), text(payload['track']), integer(payload['position'], 0))


@dataclass(frozen=True)
class SourceFrame:
    ref: FrameRef
    sample: int

    def to_payload(self):
        return {**self.ref.to_payload(), 'sample': self.sample}

    @classmethod
    def from_payload(cls, payload):
        record(payload, 'version', 'track', 'position', 'sample')
        ref = FrameRef.from_payload({key: payload[key] for key in ('version', 'track', 'position')})
        return cls(ref, integer(payload['sample']))


def init_frames(db):
    db.execute('''CREATE TABLE IF NOT EXISTS source_frames (
        version TEXT NOT NULL,
        track TEXT NOT NULL,
        position INTEGER NOT NULL CHECK (position >= 0),
        sample TEXT NOT NULL,
        PRIMARY KEY (version, track, position),
        FOREIGN KEY (version, track) REFERENCES audio_tracks(version, track)
    )''')


def insert_track_frames(db, track, samples):
    db.executemany('INSERT INTO source_frames VALUES (?, ?, ?, ?)',
                   ((track.version, track.track, position, str(sample))
                    for position, sample in enumerate(samples)))


def get_frame(db, ref):
    row = db.execute('SELECT sample FROM source_frames WHERE version = ? AND track = ? AND position = ?',
                     (ref.version, ref.track, ref.position)).fetchone()
    return SourceFrame(ref, int(row[0])) if row is not None else None


def list_frame_range(db, version, track, start, end):
    rows = db.execute('''SELECT position, sample FROM source_frames
        WHERE version = ? AND track = ? AND position >= ? AND position < ? ORDER BY position''',
                      (version, track, start, end))
    return tuple(SourceFrame(FrameRef(version, track, position), int(sample)) for position, sample in rows)
