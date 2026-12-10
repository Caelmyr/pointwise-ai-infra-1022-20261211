from base64 import b64decode, b64encode
from binascii import crc32
from json import dumps, loads
from re import fullmatch

from .contracts import Damage, Frame, MAX_LINE, identifier


def encode(entry):
    track = identifier(entry['track'])
    event = entry['event']
    if event not in ('cue', 'open', 'end'):
        raise ValueError('unsupported event')
    payload = entry.get('payload', {})
    if not isinstance(payload, dict):
        raise ValueError('payload must be an object')
    content = track.encode() + b':' + dumps({'event': event, 'payload': payload}, ensure_ascii=False,
                                             allow_nan=False, separators=(',', ':')).encode()
    frame = f'{crc32(content):08x}'.encode() + b'|' + content + b'\n'
    if len(frame) > MAX_LINE:
        raise ValueError('frame exceeds size limit')
    return frame


def decode_line(line, start):
    end = start + len(line)
    if not line.endswith(b'\n'):
        return Damage(start, end, 'incomplete_frame', True)
    if len(line) > MAX_LINE:
        return Damage(start, end, 'frame_too_long')
    checksum, marker, content = line[:-1].partition(b'|')
    if not marker or not fullmatch(rb'[0-9a-f]{8}', checksum):
        return Damage(start, end, 'bad_header')
    if int(checksum, 16) != crc32(content):
        return Damage(start, end, 'bad_crc')
    try:
        name, encoded = content.decode('utf-8').split(':', 1)
        track = identifier(name)
        body = loads(encoded)
        event = body['event']
        payload = body.get('payload', {})
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return Damage(start, end, 'bad_payload')
    if event not in ('open', 'cue', 'end') or not isinstance(payload, dict):
        return Damage(start, end, 'bad_event')
    return Frame(track, event, payload, start, end)


def decode(raw, start=0):
    begin = start
    while begin < len(raw):
        sep = raw.find(b'\n', begin)
        end = len(raw) if sep < 0 else sep + 1
        yield decode_line(raw[begin:end], begin)
        begin = end


def binary(encoded):
    if not isinstance(encoded, str):
        raise ValueError('expected Base64 text')
    return b64decode(encoded, validate=True)


def text(raw):
    return b64encode(raw).decode('ascii')
