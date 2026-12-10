from json import loads

from ..edition.service import get, scan
from ..wire.contracts import identifier, number
from .contracts import Job, Take
from .ledger import SQL, charge, fingerprint, listing, recall, set_scope, state


def register(conn, body):
    job = Job.read(body)
    current = get(conn, job.edition)
    if not set(job.tracks) <= set(current['tracks']):
        raise ValueError('reader requested unavailable tracks')
    created = set_scope(conn, job)
    return {**state(conn, job.reader), 'created': created}


def deliver(conn, body):
    action = Take.read(body)
    registered = state(conn, action.reader)
    if action.scope is not None and not set(action.scope) <= set(registered['scope']):
        raise ValueError('request reaches outside the reader scope')
    mark = fingerprint(registered['edition'], registered['scope'], action.after, action.limit, action.scope)
    remembered = recall(conn, action.reader, action.request)
    if remembered is not None:
        if remembered['fingerprint'] != mark:
            raise ValueError('request was already used with another offset or page size')
        return {**remembered['result'], 'replayed': True}
    if action.after < registered['acknowledged']:
        raise ValueError(f'offset is behind confirmed progress; continue at {registered["acknowledged"]}')
    series = scan(conn, registered['edition'], registered['scope'], action.after, action.limit + 1)
    batch = series[:action.limit]
    after = batch[-1]['byte_end'] if batch else action.after
    result = {'reader': action.reader, 'request': action.request, 'edition': registered['edition'],
              'scope': registered['scope'], 'next_offset': after,
              'more': len(series) > action.limit, 'cues': batch}
    charge(conn, action, after, len(batch), mark, result)
    return {**result, 'replayed': False}


def history(conn, body):
    reader = identifier(body['reader'])
    view = state(conn, reader)
    limit = number(body.get('limit', 20), 1, 1000)
    return {**view, 'requests': listing(conn, reader, limit)}


def forecast(conn, body):
    reader = identifier(body['reader'])
    view = state(conn, reader)
    cap = number(body.get('limit', 32), 1, 1000)
    pending = scan(conn, view['edition'], view['scope'], view['acknowledged'], cap + 1)
    return {**view, 'remaining_page': pending[:cap], 'has_next_page': len(pending) > cap}


def state_query(conn, body):
    reader = identifier(body['reader'])
    summary = state(conn, reader)
    manifest = get(conn, summary['edition'])
    return {**summary, 'checksum': manifest['checksum'], 'upstream_span': manifest['bytes'],
            'stream_remaining': manifest['bytes'] - summary['acknowledged']}


def stats(conn, body):
    reader = identifier(body['reader'])
    header = state(conn, reader)
    rows = conn.execute('''SELECT count(*),count(DISTINCT request),sum(count),min(requested),max(next_offset)
                           FROM reads WHERE reader=?''', (reader,)).fetchone()
    attempts, requests, delivered, floor, ceiling = rows
    return {**header, 'delivery_calls': attempts, 'distinct_requests': requests, 'delivery_count': delivered or 0,
            'range': [floor, ceiling] if attempts else None, 'repeat_calls': attempts - requests}


def show_request(conn, body):
    reader = identifier(body['reader'])
    key = identifier(body['request'])
    header = state(conn, reader)
    items = conn.execute('''SELECT requested,next_offset,count FROM reads WHERE reader=? AND request=?
                          ORDER BY sequence''', (reader, key)).fetchall()
    if not items:
        raise KeyError('reader has no such request')
    return {'reader': reader, 'edition': header['edition'], 'request': key, 'deliveries': [
        {'offset': before, 'next': after, 'count': count} for before, after, count in items]}


def readers_for_edition(conn, body):
    edition = get(conn, body['edition'])
    where = conn.execute('SELECT reader,scope,acknowledged FROM readers WHERE edition=? ORDER BY reader',
                         (edition['edition'],))
    return {'edition': edition['edition'], 'readers': [{'reader': name, 'scope': loads(scope), 'through': end}
                                                      for name, scope, end in where]}


def reconcile(conn, body):
    reader = identifier(body['reader'])
    header = state(conn, reader)
    rows = conn.execute('''SELECT requested,next_offset,request FROM reads WHERE reader=? ORDER BY sequence''',
                        (reader,))
    current = 0
    backward = []
    advances = 0
    for start, end, request in rows:
        if start < current:
            backward.append({'request': request, 'offset': start, 'observed_checkpoint': current})
        if end > current:
            advances += 1
            current = end
    return {'edition': header['edition'], 'reader': reader, 'historical_rewinds': backward,
            'advancing_calls': advances, 'computed_through': current, 'checkpoint': header['acknowledged']}


def remaining_tracks(conn, body):
    reader = identifier(body['reader'])
    header = state(conn, reader)
    rows = []
    for track in header['scope']:
        next_rows = scan(conn, header['edition'], [track], header['acknowledged'], 1)
        if next_rows:
            rows.append({'track': track, 'next_cue': next_rows[0]['cue'], 'byte_start': next_rows[0]['byte_start']})
    return {**header, 'next_by_track': rows}
