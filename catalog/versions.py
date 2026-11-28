from dataclasses import dataclass


@dataclass(frozen=True)
class AudioVersion:
    version: str


def init_versions(db):
    db.execute('CREATE TABLE IF NOT EXISTS audio_versions (version TEXT PRIMARY KEY NOT NULL)')


def get_audio_version(db, version):
    row = db.execute('SELECT version FROM audio_versions WHERE version = ?', (version,)).fetchone()
    return AudioVersion(*row) if row is not None else None


def insert_audio_version(db, version):
    db.execute('INSERT INTO audio_versions(version) VALUES (?)', (version,))
    return AudioVersion(version)
