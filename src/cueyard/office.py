import sqlite3
from contextlib import closing, contextmanager

from .edition import service as edition
from .index import engine as index_engine
from .index import service as index
from .reader import service as reader
from .render import service as render
from .spool import service as spool
from .wire import service as wire

SQL = '\n'.join((spool.SQL, index_engine.SQL, edition.SQL, reader.SQL))
ACTIONS = {
    'wire-encode': lambda _, d: wire.pack(d),
    'wire-inspect': lambda _, d: wire.inspect(d),
    'wire-floor': lambda _, d: wire.splice_at(d),
    'wire-at': lambda _, d: wire.frame_at(d),
    'wire-hashes': lambda _, d: wire.fingerprints(d),
    'wire-boundaries': lambda _, d: wire.boundaries(d),
    'new-upload': spool.create,
    'append': spool.add,
    'upload-status': spool.describe,
    'upload-preview': spool.preview,
    'upload-page': spool.fragment_index,
    'upload-diff': spool.comparison,
    'upload-list': spool.list_spools,
    'upload-check': spool.integrity,
    'inspect': index.report,
    'cue-bytes': index.lookup,
    'cue-page': index.inventory_page,
    'dependency-chain': index.chain,
    'timeline': index.format_timeline,
    'overlap': index.compare_tracks,
    'scan-diff': index.manifest_delta,
    'dependents': index.affected,
    'publish': edition.publish,
    'edition': lambda conn, d: edition.get(conn, d['edition']),
    'edition-list': edition.history,
    'coverage': edition.coverage,
    'cue': edition.cue,
    'edition-diff': edition.difference,
    'cue-position': edition.cue_position,
    'register-reader': reader.register,
    'take': reader.deliver,
    'reader-log': reader.history,
    'reader-next': reader.forecast,
    'reader-position': reader.state_query,
    'reader-stat': reader.stats,
    'reader-request': reader.show_request,
    'reader-list': reader.readers_for_edition,
    'reader-audit': reader.reconcile,
    'reader-tracks': reader.remaining_tracks,
    'export': render.export,
    'silence': render.silence,
    'occupancy': render.rate_by_window,
    'phrase': render.highlight,
    'export-outline': render.export_outline,
    'export-check': render.verify_export,
    'at-time': render.lines_at,
    'normalized-lines': render.normalized_lines,
}

MUTATING = {'new-upload', 'append', 'publish', 'register-reader', 'take'}


@contextmanager
def cabinet(path):
    with closing(sqlite3.connect(path, timeout=8)) as conn:
        conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('PRAGMA journal_mode=WAL')
        conn.executescript(SQL)
        yield conn


def execute(conn, action, params):
    if not isinstance(params, dict):
        raise ValueError('request body must be a JSON object')
    target = ACTIONS[action]
    with conn:
        conn.execute('BEGIN IMMEDIATE' if action in MUTATING else 'BEGIN')
        return target(conn, params)


def operation(path, action, data):
    with cabinet(path) as conn:
        return execute(conn, action, data)
