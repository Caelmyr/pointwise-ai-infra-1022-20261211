from collections import defaultdict, deque

from .assembly import captions, collect, projection


def readiness(tracks):
    closed = {name for name, part in tracks.items() if part.closed is not None and not part.problems}
    eligible = set(tracks)
    successors = defaultdict(list)
    left = {}
    for name in sorted(closed):
        refs = tracks[name].depends
        left[name] = len(refs)
        for ref in sorted(refs & closed):
            successors[ref].append(name)
    available = deque(name for name, remaining in left.items() if remaining == 0)
    ready = []
    while available:
        chosen = available.popleft()
        ready.append(chosen)
        for successor in successors[chosen]:
            left[successor] -= 1
            if left[successor] == 0:
                available.append(successor)
    # A closed track whose dependency has not closed (or carries a problem) is
    # blocked: it is never offered before the track it quotes.  A dependent that
    # closed while its dependency did not stays blocked rather than being
    # published on a range the dependency has not reached.
    qualified = set(ready)
    return list(ready), {name: sorted(tracks[name].depends - qualified)
                         for name in sorted(eligible - qualified)
                         if tracks[name].depends - qualified}


def summarize(frames):
    tracks = collect(frames)
    ready, blocked = readiness(tracks)
    snapshots = [projection(track) for _, track in sorted(tracks.items())]
    return {'tracks': snapshots, 'ready': ready, 'blocked': blocked}, {name: captions(tracks[name]) for name in ready}


def gaps(lines, start, stop):
    output = []
    for cue in lines:
        if cue['end_time'] <= start:
            continue
        if cue['start_time'] >= stop:
            break
        if cue['start_time'] > start:
            output.append([start, cue['start_time']])
        start = min(stop, cue['end_time'])
    if start < stop:
        output.append([start, stop])
    return output


def timeline(frames, name):
    universe = collect(frames)
    track = universe[name]
    data = projection(track)
    by_cue = captions(track)
    elapsed = max((item['end_time'] for item in by_cue), default=0)
    return {**data, 'time_gaps': gaps(by_cue, 0, elapsed), 'duration_ms': elapsed, 'lines': by_cue}


def synchronization(frames, left, right):
    data = collect(frames)
    a, b = data[left].lines, data[right].lines
    pairs = []
    start_a = start_b = 0
    while start_a < len(a) and start_b < len(b):
        old, new = a[start_a], b[start_b]
        low = max(old.start_time, new.start_time)
        high = min(old.end_time, new.end_time)
        if low < high:
            pairs.append({'left': old.cue, 'right': new.cue, 'start_ms': low, 'end_ms': high})
        if old.end_time <= new.end_time:
            start_a += 1
        if new.end_time <= old.end_time:
            start_b += 1
    return {'left': left, 'right': right, 'simultaneous': pairs,
            'overlap_ms': sum(row['end_ms'] - row['start_ms'] for row in pairs)}


def demanded_by(frames, name):
    universe = collect(frames)
    consumers = sorted(part for part, trace in universe.items() if name in trace.depends)
    return {'track': name, 'quoted_by': consumers, 'is_observed': name in universe,
            'end_offsets': {part: universe[part].closed for part in consumers}}
