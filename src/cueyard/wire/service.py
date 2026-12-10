from collections import Counter
from hashlib import sha256

from .contracts import Damage, number
from .frames import binary, decode, encode, text


def pack(body):
    entries = body['frames']
    if not isinstance(entries, list) or len(entries) > 30_000:
        raise ValueError('expected a list containing at most 30,000 frames')
    data = b''.join(map(encode, entries))
    return {'base64': text(data), 'bytes': len(data), 'sha256': sha256(data).hexdigest(), 'frames': len(entries)}


def inspect(body):
    raw = binary(body['base64'])
    start = number(body.get('start', 0), 0, len(raw))
    if start and raw[start - 1] != 10:
        raise ValueError('inspection begins between two frame boundaries')
    limit = number(body.get('limit', 1000), 1, 30_000)
    result = []
    for entry in decode(raw, start=start):
        if len(result) == limit:
            break
        result.append(entry)
    kinds = Counter(entry.cause if isinstance(entry, Damage) else entry.event for entry in result)
    return {'frames': [entry.record() for entry in result], 'counts': dict(kinds), 'bytes': len(raw),
            'next_byte': result[-1].end if result else start}


def splice_at(body):
    data = binary(body['base64'])
    bound = number(body['offset'], 0, len(data))
    previous = data.rfind(b'\n', 0, bound) + 1
    following = data.find(b'\n', bound)
    return {'requested': bound, 'floor': previous, 'through': len(data) if following < 0 else following + 1,
            'is_boundary': previous == bound}


def fingerprints(body):
    raw = binary(body['base64'])
    summary = []
    for item in decode(raw):
        encoded = raw[item.start:item.end]
        summary.append({'start': item.start, 'end': item.end, 'size': len(encoded),
                        'hash': sha256(encoded).hexdigest(), 'valid': not isinstance(item, Damage)})
    return {'frames': summary, 'hash': sha256(raw).hexdigest()}


def frame_at(body):
    data = binary(body['base64'])
    start = number(body['start'], 0, len(data))
    floor = data.rfind(b'\n', 0, start) + 1
    delimiter = data.find(b'\n', floor)
    end = len(data) if delimiter == -1 else delimiter + 1
    if floor == end:
        return {'frame': None, 'base64': '', 'offset': start}
    raw = data[floor:end]
    from .frames import decode_line

    return {'frame': decode_line(raw, floor).record(), 'base64': text(raw), 'offset': start}


def boundaries(body):
    raw = binary(body['base64'])
    minimum = number(body.get('after', 0), 0, len(raw))
    maximum = number(body.get('limit', 100), 1, 10_000)
    output = []
    for item in decode(raw):
        if item.end <= minimum:
            continue
        if isinstance(item, Damage) and item.eof:
            continue
        output.append(item.end)
        if len(output) > maximum:
            break
    return {'length': len(raw), 'ends': output[:maximum], 'more': len(output) > maximum}
