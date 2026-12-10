from hashlib import sha256

from ..wire.contracts import identifier, number
from ..wire.service import text
from .contracts import LIMIT_UPLOAD, Piece, Upload
from .repository import SQL, append, fragments, prepare, seal, stock


def create(conn, body):
    upload = Upload.read(body)
    new = prepare(conn, upload)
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
    expected = prior['bytes']
    if piece.start > expected:
        raise ValueError('append skips a byte range')
    if expected + len(piece.raw) > LIMIT_UPLOAD:
        raise ValueError('upload exceeds maximum size')
    stamp = append(conn, piece.spool, piece.raw, expected)
    return {'spool': piece.spool, 'accepted_from': expected, 'next_offset': expected + len(piece.raw), 'sha256': stamp}


def describe(conn, body):
    summary = matches(conn, body['spool'], body['owner'])
    parts = [{'start': low, 'end': low + len(raw), 'sha256': digest}
             for low, raw, digest in fragments(conn, summary['spool'])]
    return {**summary, 'parts': parts}


def read_bytes(conn, spool):
    stock(conn, spool)
    return b''.join(raw for _, raw, _ in fragments(conn, spool))


def preview(conn, body):
    summary = matches(conn, body['spool'], body['owner'])
    start = number(body.get('start', 0), 0, summary['bytes'])
    stop = number(body.get('end', summary['bytes']), start, summary['bytes'])
    prefix = read_bytes(conn, summary['spool'])[start:stop]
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
    old, new = read_bytes(conn, left['spool']), read_bytes(conn, right['spool'])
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
