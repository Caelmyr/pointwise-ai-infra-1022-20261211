from ..index.service import build
from ..spool.service import seal
from ..wire.contracts import identifier, number
from .contracts import Offer
from .registry import SQL, install, manifest, select

POLICIES = ('whole', 'closed')


def publish(conn, body):
    offer = Offer.load(body)
    policy = body.get('policy', 'whole')
    if policy not in POLICIES:
        raise ValueError('policy must be whole or closed')
    prior = manifest(conn, offer.edition)
    if prior is not None:
        if (prior['spool'], prior['owner']) != (offer.spool, offer.owner):
            raise ValueError('edition already sealed')
        if offer.checksum is not None and prior['checksum'] != offer.checksum:
            raise ValueError('edition checksum did not match')
        return {'status': 'existing', **prior}
    report, accepted = build(conn, body)
    if offer.checksum is not None and report['checksum'] != offer.checksum:
        raise ValueError('source bytes changed before publishing')
    published = list(report['ready'])
    if offer.tracks is not None:
        unknown = set(offer.tracks) - set(published)
        if unknown:
            raise ValueError('requested release tracks are not ready: ' + ', '.join(sorted(unknown)))
        published = list(offer.tracks)
    full = report['complete'] and not report['damage'] and not report['extra'] \
        and set(report['ready']) == set(report['expected'])
    if policy == 'whole' and not full:
        return {'status': 'waiting', 'edition': offer.edition, 'policy': policy,
                'claimable': False, 'ready': published, 'missing': report['unsupported'],
                'blocked': report['blocked'], 'damage': report['damage'],
                'range': {'first': 0, 'through': report['prefix_boundary'], 'bytes': report['bytes']}}
    if policy == 'closed' and not published:
        return {'status': 'waiting', 'edition': offer.edition, 'policy': policy,
                'claimable': False, 'ready': published, 'missing': report['unsupported'],
                'blocked': report['blocked'], 'damage': report['damage'],
                'range': {'first': 0, 'through': report['prefix_boundary'], 'bytes': report['bytes']}}
    boundaries = {entry['track']: entry['final_byte'] for entry in report['tracks']
                  if entry['track'] in published}
    through = max(boundaries.values())
    plan = {'checksum': report['checksum'], 'tracks': published, 'bytes': report['bytes'],
            'policy': policy, 'source_checksum': report['checksum'],
            'range': {'first': 0, 'through': through, 'bytes': report['bytes']},
            'track_boundaries': boundaries}
    install(conn, offer, plan, accepted)
    # A release that leaves declared tracks undecided stays open so a later,
    # complete upload of the same pack can still be published.
    if full:
        seal(conn, offer.spool)
    return {'status': 'published', **manifest(conn, offer.edition)}


def get(conn, edition):
    view = manifest(conn, identifier(edition))
    if not view:
        raise KeyError('unknown edition')
    return view


def scan(conn, name, tracks, after, limit):
    header = get(conn, name)
    if not set(tracks) <= set(header['tracks']):
        raise ValueError('request reaches outside release scope')
    after = number(after, 0, header['bytes'])
    return select(conn, name, tracks, after, limit)


def history(conn, body):
    uploader = identifier(body['owner'])
    ids = conn.execute('SELECT edition FROM editions WHERE owner=? ORDER BY rowid', (uploader,))
    return {'owner': uploader, 'editions': [manifest(conn, entry[0]) for entry in ids]}


def coverage(conn, body):
    edition = get(conn, body['edition'])
    sql = '''SELECT track,count(*),min(start_time),max(end_time),sum(end_time-start_time)
             FROM cue_index WHERE edition=? GROUP BY track'''
    tracks = {row[0]: row[1:] for row in conn.execute(sql, (edition['edition'],))}
    rows = []
    for name in edition['tracks']:
        count, start, stop, duration = tracks.get(name, (0, None, None, 0))
        rows.append({'track': name, 'count': count, 'first_ms': start, 'last_ms': stop, 'speech_ms': duration,
                     'through': edition['track_boundaries'][name]})
    return {'edition': edition['edition'], 'checksum': edition['checksum'], 'coverage': rows}


def cue(conn, body):
    edition = get(conn, body['edition'])
    track, name = identifier(body['track']), identifier(body['cue'])
    if track not in edition['tracks']:
        raise KeyError('track not in edition')
    fields = 'byte_start byte_end start_time end_time text'.split()
    row = conn.execute(f'''SELECT {','.join(fields)} FROM cue_index WHERE edition=? AND track=? AND cue=?''',
                       (edition['edition'], track, name)).fetchone()
    if row is None:
        raise KeyError('missing cue')
    return {'edition': edition['edition'], 'track': track, 'cue': name, **dict(zip(fields, row))}


def difference(conn, body):
    first, second = [get(conn, body[field]) for field in ('old', 'new')]
    previous = set(first['tracks'])
    current = set(second['tracks'])
    boundary = []
    for track in sorted(previous & current):
        old_end = first['track_boundaries'][track]
        new_end = second['track_boundaries'][track]
        if old_end != new_end:
            boundary.append({'track': track, 'old': old_end, 'new': new_end})
    return {'old': first['edition'], 'new': second['edition'], 'same_source': first['checksum'] == second['checksum'],
            'new_tracks': sorted(current - previous), 'dropped_tracks': sorted(previous - current), 'changed': boundary}


def cue_position(conn, body):
    edition = get(conn, body['edition'])
    offset = number(body['offset'], 0, edition['bytes'])
    preceding = conn.execute('''SELECT track,cue,byte_start,byte_end FROM cue_index
                              WHERE edition=? AND byte_start<=? ORDER BY byte_start DESC LIMIT 1''',
                             (edition['edition'], offset)).fetchone()
    if preceding and preceding[2] <= offset < preceding[3]:
        track, cue_name, lo, hi = preceding
        return {'offset': offset, 'inside_cue': True, 'track': track, 'cue': cue_name, 'source_range': [lo, hi]}
    return {'offset': offset, 'inside_cue': False, 'track': None, 'cue': None, 'source_range': None}
