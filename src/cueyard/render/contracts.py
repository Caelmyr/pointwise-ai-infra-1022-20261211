from dataclasses import dataclass

from ..wire.contracts import identifier, number


@dataclass(frozen=True, slots=True)
class Export:
    edition: str
    track: str
    begin: int
    stop: int
    offset: int

    @classmethod
    def read(cls, data):
        begin = number(data.get('begin_ms', 0), 0, 86_399_999)
        stop = number(data.get('stop_ms', 86_400_000), begin + 1, 86_400_000)
        shift = number(data.get('shift_ms', 0), -86_400_000, 86_400_000)
        return cls(identifier(data['edition']), identifier(data['track']), begin, stop, shift)
