from dataclasses import dataclass

from ..wire.contracts import identifier, number
from ..wire.service import binary

LIMIT_UPLOAD = 64 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class Upload:
    spool: str
    owner: str
    tracks: tuple[str, ...]

    @classmethod
    def read(cls, data):
        raw = data['tracks']
        if not isinstance(raw, list) or not 1 <= len(raw) <= 64:
            raise ValueError('one to 64 planned tracks required')
        labels = tuple(sorted(map(identifier, raw)))
        if len(set(labels)) != len(labels):
            raise ValueError('planned tracks have duplicates')
        return cls(identifier(data['spool']), identifier(data['owner']), labels)


@dataclass(frozen=True, slots=True)
class Piece:
    spool: str
    owner: str
    start: int
    raw: bytes

    @classmethod
    def read(cls, data):
        raw = binary(data['base64'])
        if not raw or len(raw) > LIMIT_UPLOAD:
            raise ValueError('append has an invalid width')
        return cls(identifier(data['spool']), identifier(data['owner']), number(data['offset'], 0, LIMIT_UPLOAD), raw)
