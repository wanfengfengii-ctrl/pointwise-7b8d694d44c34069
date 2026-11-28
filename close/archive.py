from dataclasses import dataclass

from close.coverage import RoomCoverage
from room.play_log import RoomManifest, manifest_from_payload, manifest_to_payload
from protocol import decode, encode, numbered_id


@dataclass(frozen=True)
class CloseBook:
    book_id: str
    release_id: str
    manifests: tuple[RoomManifest, ...]
    coverage: tuple[RoomCoverage, ...]

    def to_payload(self):
        return {'book_id': self.book_id, 'release_id': self.release_id,
                'manifests': {item.room: manifest_to_payload(item) for item in self.manifests},
                'coverage': {item.room: item.to_payload() for item in self.coverage}}


def init_close_archive(db):
    db.execute('''CREATE TABLE IF NOT EXISTS close_books (
        id INTEGER PRIMARY KEY,
        release INTEGER NOT NULL UNIQUE REFERENCES releases(id),
        manifests TEXT NOT NULL,
        coverage TEXT NOT NULL
    )''')


def save_close_book(db, release_id, manifests, coverage):
    manifests, coverage = tuple(manifests), tuple(coverage)
    originals = {manifest.room: manifest_to_payload(manifest) for manifest in manifests}
    results = {result.room: result.to_payload() for result in coverage}
    cursor = db.execute('INSERT INTO close_books(release, manifests, coverage) VALUES (?, ?, ?)',
                        (numbered_id(release_id, 'r'), encode(originals), encode(results)))
    return CloseBook(f'b{cursor.lastrowid}', release_id, manifests, coverage)


def _book_from_row(row):
    if row is None:
        return None
    book_id, release, manifests, coverage = row
    return CloseBook(f'b{book_id}', f'r{release}',
                     tuple(manifest_from_payload(item) for item in decode(manifests).values()),
                     tuple(RoomCoverage.from_stored(room, item) for room, item in decode(coverage).items()))


def get_book(db, book_id):
    return _book_from_row(db.execute('SELECT id, release, manifests, coverage FROM close_books WHERE id = ?',
                                    (numbered_id(book_id, 'b'),)).fetchone())


def get_book_by_release(db, release_id):
    return _book_from_row(db.execute('SELECT id, release, manifests, coverage FROM close_books WHERE release = ?',
                                    (numbered_id(release_id, 'r'),)).fetchone())
