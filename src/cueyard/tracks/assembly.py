from dataclasses import asdict

from ..wire.contracts import identifier
from .contracts import Line, Track


def open_track(track, frame):
    if track.opened is not None:
        raise ValueError('duplicate_open')
    raw = frame.payload.get('depends', [])
    if not isinstance(raw, list) or len(raw) > 64:
        raise ValueError('invalid_dependencies')
    depends = set(map(identifier, raw))
    if track.name in depends:
        raise ValueError('self_dependency')
    track.depends = depends
    track.opened = frame.start


def apply(track, frame):
    if frame.event == 'open':
        open_track(track, frame)
        return
    if track.opened is None:
        raise ValueError('missing_open')
    if track.closed is not None:
        raise ValueError('after_end')
    if frame.event == 'end':
        expectation = frame.payload.get('cues', len(track.lines))
        if type(expectation) is not int or expectation != len(track.lines):
            raise ValueError('cue_count_mismatch')
        track.closed = frame.end
        return
    line = Line.read(frame)
    if line.cue in track.seen:
        raise ValueError('duplicate_cue')
    if track.lines and line.start_time < track.lines[-1].end_time:
        raise ValueError('cue_time_rewind')
    track.lines.append(line)
    track.seen.add(line.cue)


def collect(frames):
    result = {}
    for frame in frames:
        track = result.setdefault(frame.track, Track(frame.track))
        try:
            apply(track, frame)
        except (ValueError, KeyError, TypeError) as error:
            track.reject(frame, str(error))
    return result


def projection(track):
    return {'track': track.name, 'depends': sorted(track.depends), 'opened_byte': track.opened,
            'final_byte': track.closed, 'cue_count': len(track.lines), 'problems': track.problems}


def captions(track):
    return [asdict(line) for line in track.lines]
