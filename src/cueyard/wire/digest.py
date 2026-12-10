"""Incrementally resumable SHA-256.

``hashlib`` hash objects cannot be serialised, so a pack being appended to in
several calls would have to be re-read from the first byte to keep its source
checksum.  This module keeps the eight-word SHA-256 state, the pending block and
the byte count, all of which can be stored alongside the scan cursor.
"""

from base64 import b64decode, b64encode

_MASK = 0xFFFFFFFF
_K = (
    0x428A2F98, 0x71374491, 0xB5C0FBCF, 0xE9B5DBA5, 0x3956C25B, 0x59F111F1,
    0x923F82A4, 0xAB1C5ED5, 0xD807AA98, 0x12835B01, 0x243185BE, 0x550C7DC3,
    0x72BE5D74, 0x80DEB1FE, 0x9BDC06A7, 0xC19BF174, 0xE49B69C1, 0xEFBE4786,
    0x0FC19DC6, 0x240CA1CC, 0x2DE92C6F, 0x4A7484AA, 0x5CB0A9DC, 0x76F988DA,
    0x983E5152, 0xA831C66D, 0xB00327C8, 0xBF597FC7, 0xC6E00BF3, 0xD5A79147,
    0x06CA6351, 0x14292967, 0x27B70A85, 0x2E1B2138, 0x4D2C6DFC, 0x53380D13,
    0x650A7354, 0x766A0ABB, 0x81C2C92E, 0x92722C85, 0xA2BFE8A1, 0xA81A664B,
    0xC24B8B70, 0xC76C51A3, 0xD192E819, 0xD6990624, 0xF40E3585, 0x106AA070,
    0x19A4C116, 0x1E376C08, 0x2748774C, 0x34B0BCB5, 0x391C0CB3, 0x4ED8AA4A,
    0x5B9CCA4F, 0x682E6FF3, 0x748F82EE, 0x78A5636F, 0x84C87814, 0x8CC70208,
    0x90BEFFFA, 0xA4506CEB, 0xBEF9A3F7, 0xC67178F2,
)
_INITIAL = (0x6A09E667, 0xBB67AE85, 0x3C6EF372, 0xA54FF53A,
            0x510E527F, 0x9B05688C, 0x1F83D9AB, 0x5BE0CD19)


def _rotate(value, count):
    return ((value >> count) | (value << (32 - count))) & _MASK


def _compress(words, block):
    table = [int.from_bytes(block[index:index + 4], 'big') for index in range(0, 64, 4)]
    for index in range(16, 64):
        first = table[index - 15]
        second = table[index - 2]
        table.append((table[index - 16] + (_rotate(first, 7) ^ _rotate(first, 18) ^ (first >> 3))
                      + table[index - 7] + (_rotate(second, 17) ^ _rotate(second, 19) ^ (second >> 10))) & _MASK)
    a, b, c, d, e, f, g, h = words
    for index in range(64):
        choice = (e & f) ^ (~e & g)
        majority = (a & b) ^ (a & c) ^ (b & c)
        first = (h + (_rotate(e, 6) ^ _rotate(e, 11) ^ _rotate(e, 25)) + choice + _K[index] + table[index]) & _MASK
        second = ((_rotate(a, 2) ^ _rotate(a, 13) ^ _rotate(a, 22)) + majority) & _MASK
        h, g, f, e, d, c, b, a = g, f, e, (d + first) & _MASK, c, b, a, (first + second) & _MASK
    return tuple((old + new) & _MASK for old, new in zip(words, (a, b, c, d, e, f, g, h)))


class Digest:
    """SHA-256 state that can be checkpointed between calls."""

    __slots__ = ('words', 'pending', 'count')

    def __init__(self, words=None, pending=b'', count=0):
        self.words = tuple(words) if words is not None else _INITIAL
        self.pending = bytes(pending)
        self.count = count

    def update(self, data):
        if not data:
            return self
        self.count += len(data)
        combined = self.pending + data
        boundary = len(combined) - (len(combined) % 64)
        words = self.words
        for index in range(0, boundary, 64):
            words = _compress(words, combined[index:index + 64])
        self.words = words
        self.pending = combined[boundary:]
        return self

    def _final(self):
        message = self.pending + b'\x80'
        message += b'\x00' * ((55 - len(self.pending)) % 64)
        message += (self.count * 8 & 0xFFFFFFFFFFFFFFFF).to_bytes(8, 'big')
        words = self.words
        for index in range(0, len(message), 64):
            words = _compress(words, message[index:index + 64])
        return b''.join(value.to_bytes(4, 'big') for value in words)

    def digest(self):
        return self._final()

    def hexdigest(self):
        return self.digest().hex()

    def record(self):
        return {'words': list(self.words), 'pending': b64encode(self.pending).decode('ascii'),
                'count': self.count}

    @classmethod
    def restore(cls, record):
        return cls(record['words'], b64decode(record['pending']), record['count'])
