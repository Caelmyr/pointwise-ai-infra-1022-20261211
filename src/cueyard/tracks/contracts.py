from dataclasses import dataclass, field

from ..wire.contracts import identifier, number

MAX_TIME = 86_400_000


@dataclass(frozen=True, slots=True)
class Line:
    cue: str
    start_time: int
    end_time: int
    text: str
    byte_start: int
    byte_end: int

    @classmethod
    def read(cls, frame):
        body = frame.payload
        start = number(body['start_ms'], 0, MAX_TIME - 1)
        stop = number(body['end_ms'], start + 1, MAX_TIME)
        text = body['text']
        if not isinstance(text, str) or not text.strip() or len(text) > 2048:
            raise ValueError('invalid cue text')
        return cls(identifier(body['cue']), start, stop, text, frame.start, frame.end)


@dataclass(slots=True)
class Track:
    name: str
    depends: set[str] = field(default_factory=set)
    opened: int | None = None
    closed: int | None = None
    lines: list[Line] = field(default_factory=list)
    seen: set[str] = field(default_factory=set)
    problems: list[dict] = field(default_factory=list)

    def reject(self, frame, reason):
        self.problems.append({'position': frame.start, 'reason': reason})
