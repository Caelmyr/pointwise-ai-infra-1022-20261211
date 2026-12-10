from dataclasses import dataclass

from ..wire.contracts import identifier, number


@dataclass(frozen=True, slots=True)
class Job:
    reader: str
    edition: str
    tracks: tuple[str, ...]

    @classmethod
    def read(cls, body):
        if not isinstance(body['tracks'], list) or not body['tracks']:
            raise ValueError('reader needs at least one track')
        return cls(identifier(body['reader']), identifier(body['edition']), tuple(sorted(set(map(identifier, body['tracks'])))))


@dataclass(frozen=True, slots=True)
class Take:
    reader: str
    request: str
    after: int
    limit: int
    scope: tuple[str, ...] | None

    @classmethod
    def read(cls, body):
        scope = body.get('tracks')
        if scope is not None:
            if not isinstance(scope, list) or not scope:
                raise ValueError('one or more tracks required')
            scope = tuple(sorted(set(map(identifier, scope))))
        return cls(identifier(body['reader']), identifier(body['request']),
                   number(body.get('offset', 0), 0, 64 * 1024 * 1024), number(body.get('limit', 20), 1, 1000),
                   scope)
