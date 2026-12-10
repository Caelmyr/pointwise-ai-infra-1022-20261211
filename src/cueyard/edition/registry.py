from json import dumps, loads

SQL = '''
CREATE TABLE IF NOT EXISTS editions(
    edition TEXT PRIMARY KEY,
    spool TEXT NOT NULL REFERENCES spools(spool),
    owner TEXT NOT NULL,
    manifest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cue_index(
    edition TEXT NOT NULL REFERENCES editions(edition),
    byte_start INTEGER NOT NULL,
    byte_end INTEGER NOT NULL,
    track TEXT NOT NULL,
    cue TEXT NOT NULL,
    start_time INTEGER NOT NULL,
    end_time INTEGER NOT NULL,
    text TEXT NOT NULL,
    PRIMARY KEY(edition,byte_start),
    UNIQUE(edition,track,cue)
);
CREATE INDEX IF NOT EXISTS cues_on_track ON cue_index(edition,track,byte_start);
'''


def manifest(conn, name):
    row = conn.execute('SELECT spool,owner,manifest FROM editions WHERE edition=?', (name,)).fetchone()
    if row is None:
        return None
    return {'edition': name, 'spool': row[0], 'owner': row[1], **loads(row[2])}


def install(conn, offer, plan, available):
    fields = 'byte_start byte_end track cue start_time end_time text'.split()
    conn.execute('INSERT INTO editions VALUES (?,?,?,?)', (offer.edition, offer.spool, offer.owner, dumps(plan)))
    def data():
        for track, items in available.items():
            if track not in plan['tracks']:
                continue
            for item in items:
                record = {**item, 'track': track}
                yield offer.edition, *(record[field] for field in fields)
    conn.executemany('INSERT INTO cue_index VALUES (?,?,?,?,?,?,?,?)', data())


def select(conn, edition, tracks, after, limit):
    fields = 'byte_start byte_end track cue start_time end_time text'.split()
    placeholders = ','.join('?' for _ in tracks)
    rows = conn.execute(f'''SELECT {','.join(fields)} FROM cue_index WHERE edition=?
                           AND track IN ({placeholders}) AND byte_start>=? ORDER BY byte_start LIMIT ?''',
                        (edition, *tracks, after, limit))
    return [dict(zip(fields, row)) for row in rows]
