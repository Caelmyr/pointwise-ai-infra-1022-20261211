from hashlib import sha256

from ..edition.service import get, scan
from ..tracks.service import gaps
from .contracts import Export
from .serial import clipped, plain, webvtt


def rows(conn, query):
    start = 0
    while True:
        page = scan(conn, query.edition, (query.track,), start, 512)
        if not page:
            return
        for line in page:
            if line['start_time'] >= query.stop:
                return
            if line['end_time'] > query.begin:
                yield line
        start = page[-1]['byte_end']


def export(conn, body):
    query = Export.read(body)
    header = get(conn, query.edition)
    flavor = body.get('format', 'vtt')
    exports = {'vtt': webvtt, 'text': plain}
    if flavor not in exports:
        raise ValueError('format must be vtt or text')
    valid = list(clipped(rows(conn, query), query.begin, query.stop, query.offset))
    contents = exports[flavor](valid)
    return {'edition': query.edition, 'track': query.track, 'format': flavor, 'cues': len(valid),
            'source_checksum': header['checksum'], 'sha256': sha256(contents.encode()).hexdigest(), 'content': contents}


def silence(conn, body):
    query = Export.read(body)
    uncovered = gaps(rows(conn, query), query.begin, query.stop)
    width = query.stop - query.begin
    blank = sum(hi - lo for lo, hi in uncovered)
    return {'edition': query.edition, 'track': query.track, 'duration_ms': width,
            'speech_ms': width - blank, 'silence_ms': blank, 'gaps': uncovered}


def rate_by_window(conn, body):
    from fractions import Fraction
    from ..wire.contracts import number

    query = Export.read(body)
    width = number(body.get('width_ms', 1000), 1, 60_000)
    chunks = (query.stop - query.begin + width - 1) // width
    if chunks > 10_000:
        raise ValueError('too many time buckets')
    occupied = [0] * chunks
    for row in rows(conn, query):
        begin, end = max(query.begin, row['start_time']), min(query.stop, row['end_time'])
        cursor = begin
        while cursor < end:
            bucket = (cursor - query.begin) // width
            next_edge = min(query.begin + (bucket + 1) * width, end)
            occupied[bucket] += next_edge - cursor
            cursor = next_edge
    values = []
    for index, ms in enumerate(occupied):
        start = query.begin + index * width
        stop = min(start + width, query.stop)
        values.append({'start_ms': start, 'stop_ms': stop, 'occupancy': str(Fraction(ms, stop - start))})
    return {'edition': query.edition, 'track': query.track, 'buckets': values}


def highlight(conn, body):
    query = Export.read(body)
    token = body['phrase']
    if not isinstance(token, str) or not token or len(token) > 64:
        raise ValueError('phrase requires nonempty text of up to 64 characters')
    values = []
    for row in rows(conn, query):
        label = row['text']
        at = label.find(token)
        while at != -1:
            values.append({'cue': row['cue'], 'start_char': at, 'end_char': at + len(token),
                           'start_ms': row['start_time'], 'origin_byte': row['byte_start']})
            at = label.find(token, at + len(token))
    return {'edition': query.edition, 'track': query.track, 'hits': values}


def export_outline(conn, body):
    query = Export.read(body)
    duration = sum(min(row['end_time'], query.stop) - max(row['start_time'], query.begin) for row in rows(conn, query))
    baseline = get(conn, query.edition)
    return {'reference_sha256': baseline['checksum'], 'range_ms': [query.begin, query.stop],
            'covered_ms': duration, 'checksum_scope': baseline['tracks'], 'first_byte': 0,
            'last_byte': baseline['track_boundaries'].get(query.track)}


def verify_export(conn, body):
    expected = body.get('sha256')
    observed = export(conn, body)
    return {'same': expected == observed['sha256'], 'actual': observed['sha256'],
            'format': observed['format'], 'edition': observed['edition']}


def lines_at(conn, body):
    from ..wire.contracts import number

    stamp = number(body['time_ms'], 0, 86_399_999)
    query = Export.read({**body, 'begin_ms': stamp, 'stop_ms': stamp + 1})
    matching = [{'cue': item['cue'], 'text': item['text'], 'starts_ms': item['start_time'], 'ends_ms': item['end_time']}
                for item in rows(conn, query)]
    return {'edition': query.edition, 'track': query.track, 'time_ms': stamp, 'matched': matching}


def normalized_lines(conn, body):
    query = Export.read(body)
    result = []
    for row in rows(conn, query):
        lo = max(query.begin, row['start_time'])
        hi = min(query.stop, row['end_time'])
        text = ' '.join(row['text'].split())
        result.append({'cue': row['cue'], 'length_ms': hi - lo, 'text': text,
                       'source_range': [row['byte_start'], row['byte_end']]})
    return {'edition': query.edition, 'track': query.track, 'window': [query.begin, query.stop], 'lines': result}
