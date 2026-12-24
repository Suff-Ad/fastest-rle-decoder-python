"""Run-length decoder: a3b2c1 -> aaabbc, no trailing newline.

One table lookup per pair (pair bytes viewed as an integer index),
chunked, written with one os.writev; mixed widths fall back to a
regex scan. Nothing is written until every chunk succeeds.
"""
import os
from operator import itemgetter


class Lazy(dict):  # b'a12' -> b'a' * 12, built on first sight
    def __missing__(self, key):
        if not (97 <= key[0] <= 122 or 65 <= key[0] <= 90) or not key[1:].isdigit():
            raise ValueError(key)
        value = bytes((key[0],)) * int(key[1:])
        self[key] = value
        return value


class Lazy3(dict):  # pair padded to a uint32 key -> expansion
    def __missing__(self, key):
        raw = key.to_bytes(4, "little")[:3]
        if not 97 <= raw[0] <= 122 or not raw[1:].isdigit():
            raise ValueError(key)
        value = bytes((raw[0],)) * int(raw[1:])
        self[key] = value
        return value


def emit(parts):
    total = sum(map(len, parts))
    if not total:
        return
    written = os.writev(1, parts)
    while written < total:  # partial write: resend the remainder
        rest, skip = [], written
        for part in parts:
            if skip >= len(part):
                skip -= len(part)
            elif skip:
                rest.append(memoryview(part)[skip:])
                skip = 0
            else:
                rest.append(part)
        written += os.writev(1, rest)


def general(data, end):  # mixed count widths
    if end <= 524288 and not data[:end].translate(
        None, delete=b"abcdefghijklmnopqrstuvwxyz0123456789 \t\r\n"
    ):
        # Small enough that importing re would cost more than it saves:
        # letters and digit runs separate cleanly with translate/split.
        to_newline = bytes.maketrans(b"abcdefghijklmnopqrstuvwxyz", b"\n" * 26)
        cache, parts, start = {}, [], 0
        while start < end:
            stop = min(end, start + 65536)
            while stop < end and not 97 <= data[stop] <= 122:
                stop += 1
            block = data[start:stop]
            letters = block.translate(None, delete=b"0123456789 \t\r\n")
            counts = block.translate(to_newline).split()
            if len(letters) != len(counts):
                break
            out = []
            for letter, count in zip(letters, counts):
                key = (letter, count)
                value = cache.get(key)
                if value is None:
                    value = bytes((letter,)) * int(count)
                    cache[key] = value
                out.append(value)
            parts.append(b"".join(out))
            start = stop
        else:
            return parts
    import re

    find = re.compile(rb"[a-zA-Z][0-9]+").findall
    letter = re.compile(rb"[a-zA-Z]").search
    get = Lazy().__getitem__
    parts, start = [], 0
    while start < end:
        stop = min(end, start + 65536)
        if stop < end:
            match = letter(data, stop, stop + 64)
            stop = match.start() if match else end
        found = find(data[start:stop])
        if found:
            parts.append(b"".join(map(get, found)))
        start = stop
    return parts


def fixed(data, end, width):
    body, pairs = memoryview(data)[:end], end // width
    if width == 2:  # pair as uint16 indexes the table directly
        table = [None] * 14715
        for c in range(97, 123):
            unit = bytes((c,))
            table[c + 12288 : c + 14848 : 256] = [unit * n for n in range(10)]
        keys, chunk = body.cast("H"), 16384
    elif width == 3:  # pad each pair to a uint32 key
        buf = bytearray(4 * pairs)
        buf[0::4], buf[1::4], buf[2::4] = body[0::3], body[1::3], body[2::3]
        keys, chunk = memoryview(buf).cast("I"), 8192
        if pairs >= 40000:  # prebuilding a00..z99 pays off at scale
            table = {
                c | t << 8 | o << 16: bytes((c,)) * ((t - 48) * 10 + o - 48)
                for c in range(97, 123)
                for t in range(48, 58)
                for o in range(48, 58)
            }
        else:
            table = Lazy3()
    else:  # wider counts: struct-unpack whole pairs as dict keys
        import struct

        table, chunk = Lazy(), 4096
        unpack = struct.Struct(f"{width}s" * chunk).unpack_from
        parts, step = [], width * chunk
        full = end // step * step
        for start in range(0, full, step):
            parts.append(b"".join(itemgetter(*unpack(body, start))(table)))
        if full < end:
            rest = (end - full) // width
            if rest == 1:
                parts.append(table[bytes(body[full:end])])
            elif rest:
                keys = struct.unpack(f"{width}s" * rest, body[full:end])
                parts.append(b"".join(itemgetter(*keys)(table)))
        return parts
    parts = []
    for start in range(0, pairs, chunk):
        segment = keys[start : start + chunk]
        if len(segment) == 1:
            value = table[segment[0]]
            if value is None:
                raise ValueError(segment[0])
            parts.append(value)
        else:
            parts.append(b"".join(itemgetter(*segment)(table)))
    return parts


def main():
    # program/v1 harness contract: /input -> /output when present,
    # otherwise the spec's stdin -> stdout.
    try:
        fin = os.open("/input", os.O_RDONLY)
    except OSError:
        fin = None
    if fin is not None:
        os.dup2(fin, 0)
        os.dup2(os.open("/output", os.O_WRONLY | os.O_CREAT | os.O_TRUNC), 1)
    try:
        size = os.fstat(0).st_size
    except OSError:
        size = 0
    if size > 0:  # regular file: one exact-size read
        data = os.read(0, size)
        while len(data) < size:
            chunk = os.read(0, size - len(data))
            if not chunk:
                break
            data += chunk
    else:  # pipe: read to EOF
        parts = []
        while True:
            chunk = os.read(0, 65536)
            if not chunk:
                break
            parts.append(chunk)
        data = parts[0] if len(parts) == 1 else b"".join(parts)
    end = len(data)
    while end and data[end - 1] in (10, 13, 32, 9):
        end -= 1
    if not end:
        return
    width, i, sampled = 0, 0, 0  # learn the count width from a sample
    while i < end and sampled < 64:
        if not 97 <= data[i] <= 122:
            width = 0
            break
        j = i + 1
        while j < end and 48 <= data[j] <= 57:
            j += 1
        if j == i + 1 or (width and j - i != width):
            width = 0
            break
        width, i, sampled = j - i, j, sampled + 1
    if width and end % width == 0:
        try:
            parts = fixed(data, end, width)
        except (ValueError, KeyError, IndexError, TypeError):
            parts = general(data, end)
    else:
        parts = general(data, end)
    parts.append(b"\n")
    emit(parts)


if __name__ == "__main__":
    main()
