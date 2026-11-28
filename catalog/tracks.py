from dataclasses import dataclass


@dataclass(frozen=True)
class Track:
    version: str
    track: str
    length: int


def init_tracks(db):
    db.execute('''CREATE TABLE IF NOT EXISTS audio_tracks (
        version TEXT NOT NULL REFERENCES audio_versions(version),
        track TEXT NOT NULL,
        length INTEGER NOT NULL CHECK (length > 0),
        PRIMARY KEY (version, track)
    )''')


def insert_track(db, track):
    db.execute('INSERT INTO audio_tracks VALUES (?, ?, ?)', (track.version, track.track, track.length))


def get_track(db, version, track):
    row = db.execute('SELECT version, track, length FROM audio_tracks WHERE version = ? AND track = ?',
                     (version, track)).fetchone()
    return Track(*row) if row is not None else None


def list_tracks(db, version):
    rows = db.execute('SELECT version, track, length FROM audio_tracks WHERE version = ? ORDER BY track',
                      (version,))
    return tuple(Track(*row) for row in rows)
