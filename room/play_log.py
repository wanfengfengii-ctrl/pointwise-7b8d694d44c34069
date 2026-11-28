from dataclasses import dataclass

from room.loading import get_room_load, seal_room_load
from room.receipts import PlayReceipt, list_receipts
from protocol import Problem, array, atomic, decode, encode, integer, record, room_name, text


@dataclass(frozen=True)
class RoomManifest:
    release_id: str
    room: str
    order_id: str
    request_id: str
    last_sequence: int
    receipts: tuple[PlayReceipt, ...]


def manifest_to_payload(manifest):
    return {'release_id': manifest.release_id, 'room': manifest.room, 'order_id': manifest.order_id,
            'request_id': manifest.request_id, 'last_sequence': manifest.last_sequence,
            'receipts': [receipt.to_payload() for receipt in manifest.receipts]}


def manifest_from_payload(payload):
    record(payload, 'release_id', 'room', 'order_id', 'request_id', 'last_sequence', 'receipts')
    return RoomManifest(text(payload['release_id']), room_name(payload['room']), text(payload['order_id']),
                        text(payload['request_id']), integer(payload['last_sequence'], 0),
                        tuple(PlayReceipt.from_payload(value) for value in array(payload['receipts'])))


def init_room_logs(db):
    db.execute('''CREATE TABLE IF NOT EXISTS room_manifests (
        order_id TEXT PRIMARY KEY NOT NULL REFERENCES room_loads(order_id),
        payload TEXT NOT NULL
    )''')


def get_room_manifest(db, order_id):
    row = db.execute('SELECT payload FROM room_manifests WHERE order_id = ?', (order_id,)).fetchone()
    return manifest_from_payload(decode(row[0])) if row is not None else None


def freeze_room_log(db, order_id, request_id):
    with atomic(db):
        previous = get_room_manifest(db, order_id)
        if previous is not None:
            return previous
        load = get_room_load(db, order_id)
        if load is None:
            raise Problem(404, 'not_loaded')
        receipts = list_receipts(db, order_id)
        last = receipts[-1].sequence if receipts else 0
        manifest = RoomManifest(load.order.release_id, load.order.room, order_id, request_id, last, receipts)
        seal_room_load(db, order_id)
        db.execute('INSERT INTO room_manifests VALUES (?, ?)', (order_id, encode(manifest_to_payload(manifest))))
        return manifest
