"""Incremental, resumable frame scanning for stored uploads.

The scanner stores its cursor, the bytes of the not-yet-terminated tail (bounded
by ``MAX_LINE``), a checkpointed SHA-256 state, and the assembled track ledger.
Every append feeds only the new bytes through this state, so neither appending
nor inspecting has to read the pack from its first byte again.
"""

from json import dumps, loads

from ..tracks.assembly import apply as apply_frame
from ..tracks.contracts import Line, Track
from ..tracks.service import readiness
from ..wire.contracts import Damage, Frame, MAX_LINE
from ..wire.digest import Digest
from ..wire.frames import decode_line

SQL = '''
CREATE TABLE IF NOT EXISTS scan_state(
    spool TEXT PRIMARY KEY REFERENCES spools(spool),
    cursor INTEGER NOT NULL,
    pending BLOB NOT NULL,
    pending_bytes INTEGER NOT NULL,
    digest TEXT NOT NULL,
    first_damage INTEGER,
    floor INTEGER NOT NULL,
    seqno INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS frames(
    spool TEXT NOT NULL REFERENCES spools(spool),
    seq INTEGER NOT NULL,
    start INTEGER NOT NULL,
    end INTEGER NOT NULL,
    track TEXT,
    event TEXT,
    payload TEXT,
    cause TEXT,
    eof INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(spool, seq),
    UNIQUE(spool, start)
);
CREATE INDEX IF NOT EXISTS frames_by_position ON frames(spool, start);
CREATE TABLE IF NOT EXISTS progress(
    spool TEXT NOT NULL REFERENCES spools(spool),
    track TEXT NOT NULL,
    depends TEXT NOT NULL,
    opened INTEGER,
    closed INTEGER,
    problems TEXT NOT NULL,
    PRIMARY KEY(spool, track)
);
CREATE TABLE IF NOT EXISTS progress_lines(
    spool TEXT NOT NULL,
    track TEXT NOT NULL,
    seq INTEGER NOT NULL,
    cue TEXT NOT NULL,
    start_time INTEGER NOT NULL,
    end_time INTEGER NOT NULL,
    text TEXT NOT NULL,
    byte_start INTEGER NOT NULL,
    byte_end INTEGER NOT NULL,
    PRIMARY KEY(spool, track, seq)
);
CREATE INDEX IF NOT EXISTS progress_lines_by_byte ON progress_lines(spool, byte_start);
'''


def initialize(conn, spool):
    if conn.execute('SELECT 1 FROM scan_state WHERE spool=?', (spool,)).fetchone():
        return
    conn.execute('INSERT INTO scan_state(spool,cursor,pending,pending_bytes,digest,first_damage,floor,seqno) '
                 'VALUES (?,?,?,?,?,?,?,?)',
                 (spool, 0, b'', 0, dumps(Digest().record()), None, 0, 0))


def _state(conn, spool):
    row = conn.execute('SELECT cursor,pending,pending_bytes,digest,first_damage,floor,seqno '
                       'FROM scan_state WHERE spool=?', (spool,)).fetchone()
    if row is None:
        initialize(conn, spool)
        row = conn.execute('SELECT cursor,pending,pending_bytes,digest,first_damage,floor,seqno '
                           'FROM scan_state WHERE spool=?', (spool,)).fetchone()
    return row


def _load_tracks(conn, spool):
    result = {}
    rows = conn.execute('SELECT track,depends,opened,closed,problems FROM progress WHERE spool=?',
                        (spool,))
    for name, depends, opened, closed, problems in rows:
        track = Track(name, set(loads(depends)), opened, closed)
        track.problems = loads(problems)
        result[name] = track
    for name, track in result.items():
        entries = conn.execute('''SELECT cue,start_time,end_time,text,byte_start,byte_end
                                  FROM progress_lines WHERE spool=? AND track=? ORDER BY seq''',
                               (spool, name))
        track.lines = [Line(*entry) for entry in entries]
        track.seen = {line.cue for line in track.lines}
    return result


def _save_tracks(conn, spool, tracks, prior_lines):
    for name, track in tracks.items():
        conn.execute('''INSERT INTO progress(spool,track,depends,opened,closed,problems)
                        VALUES (?,?,?,?,?,?)
                        ON CONFLICT(spool,track) DO UPDATE SET
                            depends=excluded.depends, opened=excluded.opened,
                            closed=excluded.closed, problems=excluded.problems''',
                     (spool, name, dumps(sorted(track.depends)), track.opened, track.closed,
                      dumps(track.problems, ensure_ascii=False)))
        for index in range(prior_lines.get(name, 0), len(track.lines)):
            line = track.lines[index]
            conn.execute('INSERT INTO progress_lines VALUES (?,?,?,?,?,?,?,?,?)',
                         (spool, name, index, line.cue, line.start_time, line.end_time,
                          line.text, line.byte_start, line.byte_end))


def _record(conn, spool, item, seq):
    if isinstance(item, Damage):
        conn.execute('INSERT INTO frames VALUES (?,?,?,?,?,?,?,?,?)',
                     (spool, seq, item.start, item.end, None, None, None, item.cause, int(item.eof)))
        return
    conn.execute('INSERT INTO frames VALUES (?,?,?,?,?,?,?,?,?)',
                 (spool, seq, item.start, item.end, item.track, item.event,
                  dumps(item.payload, ensure_ascii=False), None, 0))


def consume(conn, spool, data):
    """Feed bytes that were just accepted at the end of the stored stream."""
    cursor, pending, pending_bytes, digest_record, first_damage, floor, seq = _state(conn, spool)
    digest = Digest.restore(loads(digest_record))
    digest.update(data)
    tracks = _load_tracks(conn, spool)
    prior_lines = {name: len(track.lines) for name, track in tracks.items()}
    overflow = pending_bytes > MAX_LINE

    def settle(item):
        nonlocal seq, first_damage, floor
        _record(conn, spool, item, seq)
        seq += 1
        if isinstance(item, Damage):
            if first_damage is None:
                first_damage = item.start
            return
        track = tracks.setdefault(item.track, Track(item.track))
        try:
            apply_frame(track, item)
        except (ValueError, KeyError, TypeError) as error:
            track.reject(item, str(error))
        if first_damage is None:
            floor = item.end

    if overflow:
        newline = data.find(b'\n')
        if newline < 0:
            # Nothing more can be decided until a terminator arrives, and the
            # stored tail is bounded so a hostile stream cannot grow it.
            pending_bytes += len(data)
        else:
            end = cursor + pending_bytes + newline + 1
            settle(Damage(cursor, end, 'frame_too_long'))
            cursor, pending_bytes, pending = end, 0, b''
            data = data[newline + 1:]
            overflow = False
    if not overflow:
        buffer = pending + data
        offset = 0
        while True:
            newline = buffer.find(b'\n', offset)
            if newline < 0:
                break
            settle(decode_line(buffer[offset:newline + 1], cursor + offset))
            offset = newline + 1
        tail = buffer[offset:]
        cursor += offset
        pending_bytes = len(tail)
        # Keep at most the first byte past the size limit until a terminator
        # shows up; without one the rest of the line can be dropped.
        pending = tail if len(tail) <= MAX_LINE else tail[:MAX_LINE + 1]

    _save_tracks(conn, spool, tracks, prior_lines)
    conn.execute('UPDATE scan_state SET cursor=?,pending=?,pending_bytes=?,digest=?,first_damage=?,'
                 'floor=?,seqno=? WHERE spool=?',
                 (cursor, pending, pending_bytes, dumps(digest.record()), first_damage, floor, seq, spool))


def frames(conn, spool):
    """All fully determined frames, in source order, without re-parsing bytes."""
    rows = conn.execute('SELECT track,event,payload,start,end FROM frames WHERE spool=? '
                        'AND cause IS NULL ORDER BY seq', (spool,))
    return [Frame(track, event, loads(payload), start, end)
            for track, event, payload, start, end in rows]


def summary(conn, spool, expected):
    cursor, _pending, pending_bytes, digest_record, first_damage, floor, _seq = _state(conn, spool)
    byte_count = conn.execute('SELECT byte_count FROM spools WHERE spool=?', (spool,)).fetchone()[0]
    damage = [Damage(start, end, cause, bool(eof)) for start, end, cause, eof in
              conn.execute('SELECT start,end,cause,eof FROM frames WHERE spool=? AND cause IS NOT NULL '
                           'ORDER BY start', (spool,))]
    if pending_bytes:
        damage.append(Damage(cursor, cursor + pending_bytes, 'incomplete_frame', True))
    tracks = _load_tracks(conn, spool)
    ready, blocked = readiness(tracks)
    represented = set(tracks)
    unavailable = set(expected) - set(ready)
    extra = represented - set(expected)
    return {'checksum': Digest.restore(loads(digest_record)).hexdigest(), 'bytes': byte_count,
            'prefix_boundary': floor, 'pending_from': cursor, 'pending_bytes': pending_bytes,
            'damage': [item.record() for item in damage],
            'missing': sorted(set(expected) - represented), 'extra': sorted(extra),
            'unsupported': sorted(unavailable),
            'complete': not (damage or extra or unavailable),
            'tracks': [projection(track) for _, track in sorted(tracks.items())],
            'ready': ready, 'blocked': blocked}


def projection(track):
    return {'track': track.name, 'depends': sorted(track.depends), 'opened_byte': track.opened,
            'final_byte': track.closed, 'cue_count': len(track.lines), 'problems': track.problems}


def available(conn, spool, ready):
    result = {}
    for name in ready:
        rows = conn.execute('''SELECT cue,start_time,end_time,text,byte_start,byte_end
                               FROM progress_lines WHERE spool=? AND track=? ORDER BY seq''',
                            (spool, name))
        result[name] = [dict(zip(('cue', 'start_time', 'end_time', 'text', 'byte_start', 'byte_end'), row))
                        for row in rows]
    return result
