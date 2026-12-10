from dataclasses import dataclass
from re import fullmatch

MAX_LINE = 65_536


def identifier(name):
    if not isinstance(name, str) or not fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}', name):
        raise ValueError(f'bad name: {name!r}')
    return name


def number(value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f'integer required in [{minimum}, {maximum}]')
    return value


@dataclass(frozen=True, slots=True)
class Frame:
    track: str
    event: str
    payload: dict
    start: int
    end: int

    def record(self):
        return {'track': self.track, 'event': self.event, 'start': self.start,
                'end': self.end, 'payload': self.payload}


@dataclass(frozen=True, slots=True)
class Damage:
    start: int
    end: int
    cause: str
    eof: bool = False

    def record(self):
        return {'start': self.start, 'end': self.end, 'cause': self.cause, 'eof': self.eof}
