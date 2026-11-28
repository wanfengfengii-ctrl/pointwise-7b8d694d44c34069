from dataclasses import dataclass

from issue.room_orders import RoomOrder
from room.play_log import RoomManifest
from protocol import Problem


@dataclass(frozen=True)
class ReconciledRoom:
    order: RoomOrder
    manifest: RoomManifest


def reconcile_manifest(order, manifest):
    if manifest.release_id != order.release_id:
        raise Problem(409, 'manifest_release_mismatch', room=order.room)
    if (manifest.room, manifest.order_id) != (order.room, order.order_id):
        raise Problem(409, 'manifest_order_mismatch', room=order.room)
    if manifest.last_sequence != len(manifest.receipts):
        raise Problem(409, 'manifest_sequence_mismatch', room=order.room)
    permitted = {frame.ref: frame for frame in order.program}
    seen = set()
    for sequence, receipt in enumerate(manifest.receipts, 1):
        if receipt.order_id != order.order_id:
            raise Problem(409, 'receipt_order_mismatch', room=order.room)
        if receipt.sequence != sequence or receipt.request_id in seen:
            raise Problem(409, 'manifest_sequence_mismatch', room=order.room)
        if permitted.get(receipt.frame.ref) != receipt.frame:
            raise Problem(409, 'manifest_source_mismatch', room=order.room, sequence=sequence)
        seen.add(receipt.request_id)
    return ReconciledRoom(order, manifest)
