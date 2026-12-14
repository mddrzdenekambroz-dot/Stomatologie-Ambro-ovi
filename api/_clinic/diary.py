"""One shared snapshot of clinic occupancy. No patient fields or appointment history."""
from contextlib import closing
from datetime import date, datetime
import json
import sqlite3
import time
from zoneinfo import ZoneInfo


class Conflict(Exception):
    """The submitted revision is no longer current."""


_FIELDS = {'days', 'columns', 'start', 'end', 'step', 'slots'}
_INVALID = 'Neplatný přehled obsazenosti diáře.'


def _validate(grid, today):
    if type(grid) is not dict or grid.keys() != _FIELDS:
        raise ValueError(_INVALID)
    days, slots = grid['days'], grid['slots']
    if (type(days) is not list or not 1 <= len(days) <= 14
            or type(slots) is not list or len(slots) > 2000):
        raise ValueError(_INVALID)
    previous = None
    for day in days:
        if type(day) is not str or len(day) != 10:
            raise ValueError(_INVALID)
        try:
            parsed = date.fromisoformat(day)
        except ValueError:
            raise ValueError(_INVALID) from None
        if (parsed.isoformat() != day or (previous and previous >= parsed)
                or (today is not None and not -7 <= (parsed - today).days <= 90)):
            raise ValueError(_INVALID)
        previous = parsed

    columns, start, end, step = (grid[k] for k in ('columns', 'start', 'end', 'step'))
    if (any(type(n) is not int for n in (columns, start, end, step))
            or not 1 <= columns <= 12 or not 0 <= start < end <= 1440
            or step <= 0 or 60 % step or start % step or end % step):
        raise ValueError(_INVALID)

    # Comparing the next start against the last end enforces order and
    # rejects overlaps while preserving two consecutive, distinct blocks.
    last_end = None
    for slot in slots:
        if type(slot) is not list or len(slot) != 4 or any(type(n) is not int for n in slot):
            raise ValueError(_INVALID)
        day_index, column, begin, finish = slot
        if (not 0 <= day_index < len(days) or not 1 <= column <= columns
                or not start <= begin < finish <= end or begin % step or finish % step
                or (last_end and (day_index, column, begin) < last_end)):
            raise ValueError(_INVALID)
        last_end = (day_index, column, finish)


def read(store):
    # A read must not initialize a table or change the remote snapshot.
    with closing(sqlite3.connect(store.path, timeout=10)) as db:
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='diary'").fetchone()
        row = db.execute('SELECT revision, updated, grid FROM diary WHERE id=1').fetchone() if exists else None
    if row is None:
        return dict(revision=0, updated=0, grid=None)
    revision, updated, payload = row
    grid = None
    if payload is not None:
        grid = json.loads(payload)
        # A previously valid report can age out of the import window.
        _validate(grid, today=None)
    return dict(revision=revision, updated=updated, grid=grid)


def change(store, revision, grid):
    if type(revision) is not int or revision < 0:
        raise ValueError(_INVALID)
    payload = None
    if grid is not None:
        _validate(grid, datetime.now(ZoneInfo('Europe/Prague')).date())
        payload = json.dumps(grid, separators=(',', ':'), allow_nan=False)
    with closing(sqlite3.connect(store.path, timeout=10)) as db, db:
        db.execute('PRAGMA secure_delete=ON')
        db.execute('BEGIN IMMEDIATE')
        db.execute('''CREATE TABLE IF NOT EXISTS diary (
            id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL,
            updated INTEGER NOT NULL, grid TEXT)''')
        row = db.execute('SELECT revision FROM diary WHERE id=1').fetchone()
        if revision != (row[0] if row else 0):
            raise Conflict('Obsazenost diáře se mezitím změnila. Načtěte aktuální přehled.')
        updated = int(time.time())
        db.execute('REPLACE INTO diary(id, revision, updated, grid) VALUES (1, ?, ?, ?)',
                   (revision + 1, updated, payload))
    return dict(revision=revision + 1, updated=updated, grid=grid)
