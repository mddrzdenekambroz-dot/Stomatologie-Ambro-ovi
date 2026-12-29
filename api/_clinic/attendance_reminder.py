"""Determine whether a personal attendance reminder is still relevant today."""
from contextlib import closing
from datetime import date
import hmac
import re
import sqlite3

from shared_shifts import holidays


def _submitted(app, uid, month):
    """Look up only this employee's receipts, using the key from posta.deliver."""
    if not app.secret or not app.database.is_file():
        return False
    employee = hmac.new(app.secret, f'ucet-{uid}'.encode(), 'sha256').hexdigest()
    with closing(sqlite3.connect(app.database.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='report_period'").fetchone():
            return False
        # A pending SMTP receipt needs review, not another prompt to fill out the form.
        return bool(db.execute("""SELECT 1 FROM reports JOIN report_period USING(receipt)
            WHERE employee=? AND month=? AND state IN ('ok','pending') LIMIT 1""",
                               (employee, month)).fetchone())


def _amount(value):
    if value in (None, ''):
        return 0
    if isinstance(value, str) and re.fullmatch('[0-9]{1,4}', value):
        value = int(value)
    if type(value) is int and 0 <= value <= 1440 and value % 30 == 0:
        return value


def _complete(row):
    # Mirror the editable (30-minute) rows in formular.html, engine.calc.
    plan, pause, ot, credit = (_amount(row.get(k)) for k in ('plan', 'pause', 'ot', 'credit'))
    if None in (plan, pause, ot, credit):
        return False
    kind = row.get('kind') or 'work'
    times = [row.get(k) for k in ('start', 'end', 'start2', 'end2')]
    partial = row.get('partial')
    leave = _amount(row.get('leaveMinutes'))
    if partial or row.get('leaveMinutes') not in (None, ''):
        if kind != 'work' or partial not in ('vacation', 'comp', 'off', 'unpaid') or not leave:
            return False
    if kind != 'work':
        return (kind in ('vacation', 'sick', 'off', 'other', 'comp', 'unpaid')
                and (kind != 'unpaid' or row.get('credit') not in (None, '') and credit == 0)
                and (kind != 'vacation' or row.get('credit') not in (None, ''))
                and not (any(times) or pause or ot))
    if credit:
        return False
    previous = gross = lunch = 0
    for i in (0, 2):
        pair = times[i:i + 2]
        if i and not any(pair) and not row.get('split'):
            break
        if not all(isinstance(t, str) and re.fullmatch(r'(?:[01][0-9]|2[0-3]):(?:00|30)', t) for t in pair):
            return False
        start, end = (int(t[:2]) * 60 + int(t[3:]) for t in pair)
        if not previous <= start < end:
            return False
        previous = end
        gross += end - start
        lunch += max(0, min(end, 780) - max(start, 720))
    return (pause <= gross - lunch and ot <= gross - pause
            and (not partial or gross > pause and gross + leave <= 1440))


def needed(app, uid, day: date) -> bool:
    """The caller supplies the Prague date and checks permission and opt-in."""
    if day.weekday() >= 5 or day in holidays(day.year):
        return False
    month = day.isoformat()[:7]
    draft = app.data.get(uid, 'draft') or {}
    book = draft.get('months', {}).get(month)
    if book is None:
        # The weekly template is only applied when a new month is opened.
        week = draft.get('weekly')
        if isinstance(week, list) and len(week) == 7 and week[day.weekday()] == 0:
            return False
    else:
        if book.get('sent'):
            return False
        row = book.get('rows', {}).get(day.isoformat())
        if isinstance(row, dict) and (row.get('plan') in (0, '0') or _complete(row)):
            return False
    return not _submitted(app, uid, month)
