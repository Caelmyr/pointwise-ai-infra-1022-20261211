from hashlib import sha256

from ..index import engine
from ..wire.contracts import identifier, number
from ..wire.service import binary, text
from .contracts import LIMIT_UPLOAD, Piece, Upload
from .repository import SQL, append, fragments, prepare, seal, stock, stretch


def create(conn, body):
    upload = Upload.read(body)
    new = prepare(conn, upload)
    if new:
        engine.initialize(conn, upload.spool)
    return {**stock(conn, upload.spool), 'created': new}


def matches(conn, spool, owner):
    summary = stock(conn, identifier(spool))
    if summary['owner'] != identifier(owner):
        raise ValueError('supplied uploader does not own this spool')
    return summary


def add(conn, body):
    piece = Piece.read(body)
    prior = matches(conn, piece.spool, piece.owner)
    if prior['sealed']:
        raise ValueError('spool is sealed')
    confirmed = prior['bytes']
    if piece.start > confirmed:
        raise ValueError('append skips a byte range')
    overlap = confirmed - piece.start
    if overlap > len(piece.raw):
        raise ValueError('append covers only already confirmed bytes')
    if overlap and stretch(conn, piece.spool, piece.start, confirmed) != piece.raw[:overlap]:
        raise ValueError('append conflicts with confirmed bytes')
    fresh = piece.raw[overlap:]
    if not fresh:
        return {'spool': piece.spool, 'accepted_from': confirmed, 'next_offset': confirmed,
                'sha256': sha256(piece.raw).hexdigest(), 'appended': 0, 'overlapped': True}
    if confirmed + len(fresh) > LIMIT_UPLOAD:
        raise ValueError('upload exceeds maximum size')
    stamp = append(conn, piece.spool, fresh, confirmed)
    engine.consume(conn, piece.spool, fresh)
    return {'spool': piece.spool, 'accepted_from': confirmed, 'next_offset': confirmed + len(fresh),
            'sha256': stamp, 'appended': len(fresh), 'overlapped': bool(overlap)}


def describe(conn, body):
    summary = matches(conn, body['spool'], body['owner'])
    parts = [{'start': low, 'end': low + len(raw), 'sha256': digest}
             for low, raw, digest in fragments(conn, summary['spool'])]
    return {**summary, 'parts': parts}


def preview(conn, body):
    summary = matches(conn, body['spool'], body['owner'])
    start = number(body.get('start', 0), 0, summary['bytes'])
    stop = number(body.get('end', summary['bytes']), start, summary['bytes'])
    prefix = stretch(conn, summary['spool'], start, stop)
    return {'start': start, 'end': stop, 'base64': text(prefix), 'sha256': sha256(prefix).hexdigest()}


def fragment_index(conn, data):
    summary = matches(conn, data['spool'], data['owner'])
    start = number(data.get('after', 0), 0, summary['bytes'])
    limit = number(data.get('limit', 100), 1, 5000)
    rows = conn.execute('''SELECT start,length(raw),sha256 FROM pages WHERE spool=? AND start>=?
                           ORDER BY start LIMIT ?''', (summary['spool'], start, limit + 1)).fetchall()
    result = [{'offset': offset, 'bytes': length, 'sha256': digest} for offset, length, digest in rows[:limit]]
    return {'spool': summary['spool'], 'fragments': result, 'next': rows[limit][0] if len(rows) > limit else None}


def comparison(conn, data):
    left = matches(conn, data['left'], data['owner'])
    right = matches(conn, data['right'], data['owner'])
    old, new = stretch(conn, left['spool'], 0, left['bytes']), stretch(conn, right['spool'], 0, right['bytes'])
    prefix = min(len(old), len(new))
    if old[:prefix] != new[:prefix]:
        # Bisect the common byte prefix to keep the reported offset independent of fragment size.
        lo, hi = 0, prefix
        while lo < hi:
            middle = (lo + hi + 1) // 2
            if old[:middle] == new[:middle]:
                lo = middle
            else:
                hi = middle - 1
        prefix = lo
    return {'left': left['spool'], 'right': right['spool'], 'prefix_bytes': prefix,
            'identical': prefix == len(old) == len(new), 'left_length': len(old), 'right_length': len(new)}


def list_spools(conn, body):
    owner = identifier(body['owner'])
    keys = conn.execute('SELECT spool FROM spools WHERE owner=? ORDER BY spool', (owner,))
    return {'owner': owner, 'spools': [stock(conn, name) for name, in keys]}


def integrity(conn, data):
    summary = matches(conn, data['spool'], data['owner'])
    position = 0
    faults = []
    combined = sha256()
    for start, raw, expected in fragments(conn, summary['spool']):
        if position != start or sha256(raw).hexdigest() != expected:
            faults.append(start)
        position = start + len(raw)
        combined.update(raw)
    return {'spool': summary['spool'], 'continuous': not faults and position == summary['bytes'],
            'damaged_offsets': faults, 'sha256': combined.hexdigest(), 'bytes_seen': position}
