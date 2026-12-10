import json
import os
import sys
from argparse import ArgumentParser
from pathlib import Path

from .diagnose import bench, demo, fuzz
from .gateway import serve
from .office import ACTIONS, cabinet, operation


def main(argv=None):
    parser = ArgumentParser(prog='cueyard')
    parser.add_argument('--db', default=os.environ.get('CUEYARD_DB', 'cueyard.sqlite'))
    modes = parser.add_subparsers(dest='verb', required=True)
    modes.add_parser('demo')
    timing = modes.add_parser('bench')
    timing.add_argument('--cues', type=int, default=600)
    timing.add_argument('--rounds', type=int, default=5)
    generated = modes.add_parser('fuzz')
    generated.add_argument('--rounds', type=int, default=30)
    generated.add_argument('--seed', type=int, default=30)
    gateway = modes.add_parser('serve')
    gateway.add_argument('--host', default='127.0.0.1')
    gateway.add_argument('--port', type=int, default=8080)
    job = modes.add_parser('run')
    job.add_argument('action', choices=sorted(ACTIONS))
    job.add_argument('data', default='-', nargs='?')
    args = parser.parse_args(argv)
    try:
        if args.verb == 'serve':
            serve(args.db, args.host, args.port)
            return 0
        if args.verb == 'demo':
            with cabinet(':memory:') as conn:
                result = demo(conn)
        elif args.verb == 'bench':
            if not 1 <= args.cues <= 12_000 or not 1 <= args.rounds <= 100:
                parser.error('unsupported benchmark size')
            result = bench(args.cues, args.rounds)
        elif args.verb == 'fuzz':
            if not 1 <= args.rounds <= 1000:
                parser.error('round count must be 1..1000')
            result = fuzz(args.rounds, args.seed)
        else:
            payload = sys.stdin.read() if args.data == '-' else Path(args.data).read_text(encoding='utf-8')
            result = operation(args.db, args.action, json.loads(payload))
    except (KeyError, ValueError, TypeError, OSError) as problem:
        print(json.dumps({'error': str(problem)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
