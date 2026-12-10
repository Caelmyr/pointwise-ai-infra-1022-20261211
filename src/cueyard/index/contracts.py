from dataclasses import dataclass

from ..wire.contracts import identifier, number


@dataclass(frozen=True, slots=True)
class Scan:
    spool: str
    owner: str

    @classmethod
    def load(cls, body):
        return cls(identifier(body['spool']), identifier(body['owner']))


@dataclass(frozen=True, slots=True)
class Range:
    track: str
    first: int
    through: int

    @classmethod
    def load(cls, body, length):
        first = number(body.get('first', 0), 0, length)
        return cls(identifier(body['track']), first, number(body.get('through', length), first, length))
