from json import dumps, loads

SQL = '''
CREATE TABLE IF NOT EXISTS readers(
    reader TEXT PRIMARY KEY,
    edition TEXT NOT NULL REFERENCES editions(edition),
    scope TEXT NOT NULL,
    acknowledged INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS reads(
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    reader TEXT REFERENCES readers(reader),
    request TEXT NOT NULL,
    requested INTEGER NOT NULL,
    next_offset INTEGER NOT NULL,
    count INTEGER NOT NULL,
    fingerprint TEXT NOT NULL DEFAULT '',
    result TEXT NOT NULL DEFAULT '',
    UNIQUE(reader, request)
);
CREATE INDEX IF NOT EXISTS reads_by_reader ON reads(reader);
'''


def state(conn, reader):
    row = conn.execute('SELECT edition,scope,acknowledged FROM readers WHERE reader=?', (reader,)).fetchone()
    if row is None:
        raise KeyError('unregistered reader')
    return {'reader': reader, 'edition': row[0], 'scope': loads(row[1]), 'acknowledged': row[2]}


def set_scope(conn, job):
    before = conn.execute('SELECT edition,scope FROM readers WHERE reader=?', (job.reader,)).fetchone()
    value = job.edition, dumps(job.tracks)
    if before is None:
        conn.execute('INSERT INTO readers(reader,edition,scope) VALUES (?,?,?)', (job.reader, *value))
        return True
    if before != value:
        raise ValueError('reader already bound to another deliverable')
    return False


def fingerprint(edition, scope, offset, limit, requested=None):
    return dumps([edition, list(scope), offset, limit, None if requested is None else list(requested)],
                 separators=(',', ':'))


def recall(conn, reader, request):
    row = conn.execute('SELECT requested,next_offset,count,fingerprint,result FROM reads '
                       'WHERE reader=? AND request=?', (reader, request)).fetchone()
    if row is None:
        return None
    return {'requested': row[0], 'next_offset': row[1], 'count': row[2],
            'fingerprint': row[3], 'result': loads(row[4]) if row[4] else None}


def charge(conn, action, next_offset, count, mark, result):
    conn.execute('INSERT INTO reads(reader,request,requested,next_offset,count,fingerprint,result) '
                 'VALUES (?,?,?,?,?,?,?)',
                 (action.reader, action.request, action.after, next_offset, count, mark,
                  dumps(result, ensure_ascii=False)))
    acknowledged = conn.execute('SELECT acknowledged FROM readers WHERE reader=?', (action.reader,)).fetchone()[0]
    conn.execute('UPDATE readers SET acknowledged=? WHERE reader=?',
                 (max(acknowledged, next_offset), action.reader))


def listing(conn, reader, limit):
    entries = conn.execute('''SELECT request,requested,next_offset,count FROM reads WHERE reader=?
                             ORDER BY sequence DESC LIMIT ?''', (reader, limit))
    return [{'request': name, 'offset': old, 'next_offset': new, 'cues_delivered': count}
            for name, old, new, count in entries]
