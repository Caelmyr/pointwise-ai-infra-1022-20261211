from random import Random
from statistics import quantiles
from time import perf_counter
from tracemalloc import get_traced_memory, start, stop

from .office import cabinet, execute
from .wire.service import binary, text


def frames(size):
    intro = [{'track': 'dry', 'event': 'open'}, {'track': 'ref', 'event': 'open', 'payload': {'depends': ['dry']}}]
    for row in range(size):
        for track, line in [('dry', '開場'), ('ref', 'préparation')]:
            payload = {'cue': f'cue-{row}', 'start_ms': row * 150, 'end_ms': row * 150 + 70, 'text': line}
            intro.append({'track': track, 'event': 'cue', 'payload': payload})
    return intro + [{'track': track, 'event': 'end', 'payload': {'cues': size}} for track in ('dry', 'ref')]


def setup(conn, series):
    return execute(conn, 'new-upload', {'spool': 'inbox', 'owner': 'align', 'tracks': ['dry', 'ref']})


def append_many(conn, parts):
    location = {'spool': 'inbox', 'owner': 'align'}
    cursor = 0
    for part in parts:
        output = execute(conn, 'append', {**location, 'offset': cursor, 'base64': text(part)})
        cursor = output['next_offset']
    return location


def demo(conn):
    rows = frames(3)
    packet = execute(conn, 'wire-encode', {'frames': rows})
    data = binary(packet['base64'])
    setup(conn, rows)
    claimed = append_many(conn, (data[i:i + 127] for i in range(0, len(data), 127)))
    summary = execute(conn, 'inspect', claimed)
    edition = execute(conn, 'publish', {**claimed, 'edition': 'crop', 'checksum': packet['sha256']})
    reader = execute(conn, 'register-reader', {'edition': 'crop', 'reader': 'desk', 'tracks': ['dry']})
    batch = execute(conn, 'take', {'reader': 'desk', 'request': 'take-1', 'limit': 2})
    return {'scan': summary, 'edition': edition, 'reader': reader, 'delivery': batch}


def bench(size, repeat):
    results = []
    with cabinet(':memory:') as conn:
        rows = frames(size)
        header = execute(conn, 'wire-encode', {'frames': rows})
        setup(conn, rows)
        location = append_many(conn, [binary(header['base64'])])
        start()
        try:
            for _ in range(repeat):
                baseline = perf_counter()
                execute(conn, 'inspect', location)
                results.append(perf_counter() - baseline)
            peak = get_traced_memory()[1]
        finally:
            stop()
    measured = quantiles(results, n=20, method='inclusive')[-1] if repeat > 1 else results[0]
    return {'frames': len(rows), 'bytes': header['bytes'], 'frames_per_second': len(rows) * repeat / sum(results),
            'p95_ms': 1000 * measured, 'peak_bytes': peak}


def fuzz(rounds, seed):
    random = Random(seed)
    rows = frames(4)
    with cabinet(':memory:') as conn:
        packed = execute(conn, 'wire-encode', {'frames': rows})
    data = binary(packed['base64'])
    canonical = None
    for _ in range(rounds):
        with cabinet(':memory:') as conn:
            setup(conn, rows)
            size = random.randint(1, 75)
            location = append_many(conn, (data[i:i + size] for i in range(0, len(data), size)))
            observed = execute(conn, 'inspect', location)
            if canonical is None:
                canonical = observed
            if not observed['complete'] or observed != canonical:
                raise AssertionError('split affects valid spool inspection')
    return {'rounds': rounds, 'seed': seed, 'sha256': packed['sha256'], 'tested_bytes': len(data) * rounds}
