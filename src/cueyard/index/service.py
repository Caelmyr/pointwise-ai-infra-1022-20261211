from json import loads

from ..spool.service import matches
from ..wire.contracts import identifier, number
from . import engine
from .contracts import Range, Scan

SQL = engine.SQL


def build(conn, body):
    query = Scan.load(body)
    header = matches(conn, query.spool, query.owner)
    summary = engine.summary(conn, query.spool, header['tracks'])
    return {**summary, 'spool': query.spool, 'expected': header['tracks']}, engine.available(
        conn, query.spool, summary['ready'])


def report(conn, body):
    summary, _ = build(conn, body)
    return summary


def lookup(conn, body):
    summary, available = build(conn, body)
    bounds = Range.load(body, summary['bytes'])
    entries = available.get(bounds.track, [])
    rows = list(intersects(entries, bounds.first, bounds.through)) if bounds.first < bounds.through else []
    return {'spool': summary['spool'], 'track': bounds.track, 'ready': bounds.track in available,
            'interval': [bounds.first, bounds.through], 'cues': rows}


def inventory_page(conn, data):
    report, lines = build(conn, data)
    limit = number(data.get('limit', 32), 1, 1000)
    after = number(data.get('after', 0), 0, report['bytes'])
    rows = [row for row in caption_rows(lines) if row['byte_start'] >= after][:limit + 1]
    return {'spool': report['spool'], 'checksum': report['checksum'], 'cues': rows[:limit],
            'next': rows[limit - 1]['byte_end'] if len(rows) > limit else None}


def chain(conn, body):
    summary, _ = build(conn, body)
    name = identifier(body['track'])
    tables = {row['track']: row['depends'] for row in summary['tracks']}
    if name not in tables:
        raise KeyError('track has no parsed open frame')
    seen = set()
    pending = list(tables[name])
    while pending:
        ref = pending.pop()
        if ref not in seen:
            seen.add(ref)
            pending.extend(tables.get(ref, []))
    missing = seen - tables.keys()
    return {'root': name, 'transitive': sorted(seen), 'missing': sorted(missing), 'cycle_through_root': name in seen}


def events(conn, body):
    request = Scan.load(body)
    overview = matches(conn, request.spool, request.owner)
    targets = set(overview['tracks'])
    name = identifier(body['track'])
    if name not in targets:
        raise KeyError('track not declared for spool')
    return [item for item in engine.frames(conn, request.spool) if item.track == name]


def format_timeline(conn, body):
    from ..tracks.service import timeline

    name = identifier(body['track'])
    return timeline(events(conn, body), name)


def compare_tracks(conn, body):
    from ..tracks.service import synchronization
    from itertools import chain as concatenate

    left, right = identifier(body['left']), identifier(body['right'])
    a = events(conn, {**body, 'track': left})
    b = events(conn, {**body, 'track': right})
    return synchronization(concatenate(a, b), left, right)


def manifest_delta(conn, body):
    left, right = body['left'], body['right']
    previous = report(conn, {**body, 'spool': left})
    current = report(conn, {**body, 'spool': right})
    first, second = set(previous['ready']), set(current['ready'])
    return {'left': left, 'right': right, 'newly_usable': sorted(second - first), 'lost': sorted(first - second),
            'stable': sorted(first & second), 'byte_change': current['bytes'] - previous['bytes']}


def affected(conn, body):
    from ..tracks.service import demanded_by

    request = Scan.load(body)
    matches(conn, request.spool, request.owner)
    return demanded_by(engine.frames(conn, request.spool), identifier(body['track']))


def caption_rows(payload):
    ordered = []
    for track, items in payload.items():
        ordered.extend({'track': track, **item} for item in items)
    return sorted(ordered, key=lambda item: item['byte_start'])


def intersects(rows, first, stop):
    for item in rows:
        if item['byte_start'] >= stop:
            break
        if item['byte_end'] > first:
            yield item
