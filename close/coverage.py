from dataclasses import dataclass

from catalog.frames import SourceFrame
from close.reconcile import ReconciledRoom
from room.receipts import PlayReceipt


@dataclass(frozen=True)
class RoomCoverage:
    room: str
    played: tuple[PlayReceipt, ...]
    unplayed: tuple[SourceFrame, ...]

    def to_payload(self):
        return {'played': [receipt.to_payload() for receipt in self.played],
                'unplayed': [frame.to_payload() for frame in self.unplayed]}

    @classmethod
    def from_stored(cls, room, payload):
        return cls(room, tuple(PlayReceipt.from_payload(value) for value in payload['played']),
                   tuple(SourceFrame.from_payload(value) for value in payload['unplayed']))


def calculate_room_coverage(reconciled: ReconciledRoom):
    played = reconciled.manifest.receipts
    heard = {receipt.frame.ref for receipt in played}
    unplayed = tuple(frame for frame in reconciled.order.program if frame.ref not in heard)
    return RoomCoverage(reconciled.order.room, played, unplayed)
