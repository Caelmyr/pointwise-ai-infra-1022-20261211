from hashlib import sha256

from ..tracks.service import summarize
from ..wire.contracts import Damage
from ..wire.service import decode


def inventory(raw, expected):
    frames = []
    damage = []
    floor = 0
    first_broken = None
    extra = set()
    for value in decode(raw):
        if isinstance(value, Damage):
            if first_broken is None:
                first_broken = value.start
            damage.append(value.record())
            continue
        if first_broken is None:
            floor = value.end
        if value.track not in expected:
            extra.add(value.track)
        frames.append(value)
    tracks, captions = summarize(frames)
    ready = set(tracks['ready'])
    represented = {item['track'] for item in tracks['tracks']}
    unavailable = set(expected) - ready
    return {'checksum': sha256(raw).hexdigest(), 'bytes': len(raw), 'prefix_boundary': floor,
            'damage': damage, 'missing': sorted(set(expected) - represented), 'extra': sorted(extra),
            'unsupported': sorted(unavailable), 'complete': not (damage or extra or unavailable),
            **tracks}, captions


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
