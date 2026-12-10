from hashlib import sha256
from json import dumps, loads

SQL = '''
CREATE TABLE IF NOT EXISTS spools(
    spool TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    tracks TEXT NOT NULL,
    byte_count INTEGER NOT NULL,
    stamped INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS pages(
    spool TEXT NOT NULL REFERENCES spools(spool),
    start INTEGER NOT NULL,
    raw BLOB NOT NULL,
    sha256 TEXT NOT NULL,
    PRIMARY KEY (spool, start)
);
'''


def prepare(conn, upload):
    claimed = conn.execute('SELECT owner,tracks FROM spools WHERE spool=?', (upload.spool,)).fetchone()
    expected = upload.owner, dumps(upload.tracks)
    if claimed is not None:
        if tuple(claimed) != expected:
            raise ValueError('upload has a different owner or declared tracks')
        return False
    conn.execute('INSERT INTO spools(spool,owner,tracks,byte_count) VALUES (?,?,?,0)', (upload.spool, *expected))
    return True


def stock(conn, name):
    row = conn.execute('SELECT owner,tracks,byte_count,stamped FROM spools WHERE spool=?', (name,)).fetchone()
    if row is None:
        raise KeyError('unknown spool')
    return {'spool': name, 'owner': row[0], 'tracks': loads(row[1]), 'bytes': row[2], 'sealed': bool(row[3])}


def stretch(conn, name, start, stop):
    """Bytes already stored in the half-open range, assembled from pages."""
    output = bytearray()
    rows = conn.execute('SELECT start,length(raw) FROM pages WHERE spool=? AND start<? ORDER BY start',
                        (name, stop)).fetchall()
    for offset, width in rows:
        finish = offset + width
        if finish <= start:
            continue
        low, high = max(start, offset), min(stop, finish)
        if low >= high:
            continue
        piece = conn.execute('SELECT substr(raw,?,?) FROM pages WHERE spool=? AND start=?',
                             (low - offset + 1, high - low, name, offset)).fetchone()
        output += piece[0]
    return bytes(output)


def append(conn, name, raw, start):
    stamp = sha256(raw).hexdigest()
    conn.execute('INSERT INTO pages VALUES (?,?,?,?)', (name, start, raw, stamp))
    conn.execute('UPDATE spools SET byte_count=? WHERE spool=?', (start + len(raw), name))
    return stamp


def fragments(conn, name):
    return conn.execute('SELECT start,raw,sha256 FROM pages WHERE spool=? ORDER BY start', (name,))


def seal(conn, name):
    conn.execute('UPDATE spools SET stamped=1 WHERE spool=?', (name,))
