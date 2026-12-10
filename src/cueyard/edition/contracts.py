from dataclasses import dataclass
from re import fullmatch

from ..wire.contracts import identifier


@dataclass(frozen=True, slots=True)
class Offer:
    edition: str
    spool: str
    owner: str
    checksum: str | None
    tracks: tuple[str, ...] | None = None

    @classmethod
    def load(cls, body):
        check = body.get('checksum')
        if check is not None and (not isinstance(check, str) or not fullmatch('[0-9a-f]{64}', check)):
            raise ValueError('invalid spool checksum')
        scope = body.get('tracks')
        if scope is not None:
            if not isinstance(scope, list) or not scope:
                raise ValueError('one or more release tracks required')
            scope = tuple(sorted(set(map(identifier, scope))))
        return cls(identifier(body['edition']), identifier(body['spool']), identifier(body['owner']), check, scope)
