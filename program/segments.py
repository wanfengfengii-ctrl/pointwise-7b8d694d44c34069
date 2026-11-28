from dataclasses import dataclass

from catalog.source_read import read_source_window
from protocol import integer, record, text


@dataclass(frozen=True)
class SegmentWindow:
    version: str
    track: str
    start: int
    end: int

    def to_payload(self):
        return {'version': self.version, 'track': self.track, 'start': self.start, 'end': self.end}

    @classmethod
    def from_payload(cls, payload):
        record(payload, 'version', 'track', 'start', 'end')
        return cls(text(payload['version']), text(payload['track']),
                   integer(payload['start'], 0), integer(payload['end'], 0))


def expand_segment(db, segment):
    return read_source_window(db, segment.version, segment.track, segment.start, segment.end)


def validate_segment(db, segment):
    expand_segment(db, segment)
