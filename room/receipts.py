from dataclasses import dataclass

from catalog.frames import SourceFrame
from protocol import Problem, decode, encode, integer, record, text


@dataclass(frozen=True)
class PlayReceipt:
    order_id: str
    request_id: str
    sequence: int
    frame: SourceFrame
    change_id: str | None = None

    def to_payload(self):
        payload = {'order_id': self.order_id, 'request_id': self.request_id,
                   'sequence': self.sequence, 'frame': self.frame.to_payload()}
        if self.change_id is not None:
            payload['change_id'] = self.change_id
        return payload

    @classmethod
    def from_payload(cls, payload):
        fields = ('order_id', 'request_id', 'sequence', 'frame')
        record(payload, *fields)
        return cls(text(payload['order_id']), text(payload['request_id']), integer(payload['sequence'], 1),
                   SourceFrame.from_payload(payload['frame']))


def init_receipts(db):
    db.execute('''CREATE TABLE IF NOT EXISTS play_receipts (
        order_id TEXT NOT NULL REFERENCES room_loads(order_id),
        request_id TEXT NOT NULL,
        sequence INTEGER NOT NULL CHECK (sequence > 0),
        frame TEXT NOT NULL,
        change_id TEXT,
        PRIMARY KEY (order_id, request_id),
        UNIQUE (order_id, sequence)
    )''')


def _read_row(order_id, row):
    request_id, sequence, frame, change_id = row
    return PlayReceipt(order_id, request_id, sequence, SourceFrame.from_payload(decode(frame)), change_id)


def find_receipt(db, order_id, request_id):
    row = db.execute('''SELECT request_id, sequence, frame, change_id FROM play_receipts
        WHERE order_id = ? AND request_id = ?''', (order_id, request_id)).fetchone()
    return _read_row(order_id, row) if row is not None else None


def get_receipt(db, order_id, request_id):
    receipt = find_receipt(db, order_id, request_id)
    if receipt is None:
        raise Problem(404, 'unknown_receipt')
    return receipt


def insert_receipt(db, receipt):
    db.execute('INSERT INTO play_receipts VALUES (?, ?, ?, ?, ?)',
               (receipt.order_id, receipt.request_id, receipt.sequence,
                encode(receipt.frame.to_payload()), receipt.change_id))


def list_receipts(db, order_id):
    rows = db.execute('''SELECT request_id, sequence, frame, change_id FROM play_receipts
        WHERE order_id = ? ORDER BY sequence''', (order_id,))
    return tuple(_read_row(order_id, row) for row in rows)


def list_played_refs(db, order_id):
    rows = db.execute('SELECT DISTINCT frame FROM play_receipts WHERE order_id = ?', (order_id,))
    return tuple(SourceFrame.from_payload(decode(row[0])).ref for row in rows)


def last_play_sequence(db, order_id):
    return db.execute('SELECT COALESCE(MAX(sequence), 0) FROM play_receipts WHERE order_id = ?',
                      (order_id,)).fetchone()[0]
