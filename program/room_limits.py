from dataclasses import dataclass

from protocol import integer, room_name


@dataclass(frozen=True)
class RoomLimitResult:
    room: str
    count: int
    capacity: int

    @property
    def eligible(self):
        return self.count <= self.capacity

    def to_payload(self):
        return {'room': self.room, 'count': self.count, 'capacity': self.capacity, 'eligible': self.eligible}


def evaluate_room_limit(room, frames, capacity):
    return RoomLimitResult(room_name(room), len(frames), integer(capacity, 0))
