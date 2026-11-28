from close.archive import get_book_by_release, save_close_book
from close.coverage import calculate_room_coverage
from close.reconcile import reconcile_manifest
from issue.history import get_release_orders
from room.play_log import manifest_from_payload
from protocol import ROOMS, Problem, atomic


def require_room_manifests(payload):
    if not isinstance(payload, dict) or set(payload).difference(ROOMS):
        raise Problem(400, 'invalid_manifests')
    missing = [room for room in ROOMS if room not in payload]
    if missing:
        raise Problem(409, 'missing_manifests', missing=missing)
    return {room: manifest_from_payload(payload[room]) for room in ROOMS}


def close_release(db, release_id, submitted):
    manifests = require_room_manifests(submitted)
    with atomic(db):
        orders = get_release_orders(db, release_id)
        reconciled = tuple(reconcile_manifest(orders[room], manifests[room]) for room in ROOMS)
        originals = tuple(item.manifest for item in reconciled)
        book = get_book_by_release(db, release_id)
        if book is not None:
            if book.manifests != originals:
                raise Problem(409, 'close_book_conflict')
            return book
        coverage = tuple(calculate_room_coverage(item) for item in reconciled)
        return save_close_book(db, release_id, originals, coverage)
