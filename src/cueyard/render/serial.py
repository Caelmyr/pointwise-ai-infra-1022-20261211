from html import escape


def clock(millis):
    earlier, sub = divmod(millis, 1000)
    earlier, seconds = divmod(earlier, 60)
    hours, minutes = divmod(earlier, 60)
    return f'{hours:02}:{minutes:02}:{seconds:02}.{sub:03}'


def sanitized(message):
    return '\n'.join(escape(line, quote=False) for line in message.splitlines() if line.strip())


def clipped(cues, start, stop, shift):
    for line in cues:
        low = max(start, line['start_time']) - start + shift
        high = min(stop, line['end_time']) - start + shift
        start_time = max(0, low)
        if start_time >= high:
            continue
        yield {**line, 'start_time': start_time, 'end_time': high}


def webvtt(items):
    pieces = ['WEBVTT']
    for item in items:
        begin = clock(item['start_time'])
        finish = clock(item['end_time'])
        pieces.append(f"{item['cue']}\n{begin} --> {finish}\n{sanitized(item['text'])}")
    return '\n\n'.join(pieces) + '\n'


def plain(items):
    rows = []
    for item in items:
        low, high = clock(item['start_time']), clock(item['end_time'])
        cleaned = ' '.join(item['text'].split())
        rows.append(f'[{low} - {high}] {cleaned}')
    return '\n'.join(rows) + ('\n' if rows else '')
