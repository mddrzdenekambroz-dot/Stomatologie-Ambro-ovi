"""Server-side access to a single clinic module, shared with the owner's dashboard."""
from datetime import date
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager, closing
import json

import shared_ops
import shared_team
import staff
import shared_shifts
import supplier_orders


class Conflict(Exception):
    pass


@contextmanager
def _transaction(store, write=False):
    with closing(sqlite3.connect(store.path,timeout=10)) as db, db:
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield db


def _load(db, owner):
    records = {k:json.loads(v) for k,v in db.execute(
        "SELECT kind,value FROM state WHERE owner=? AND kind IN ('manager','revision')",(owner,))}
    return records.get('manager'), records.get('revision',0)


def _put(db,owner,kind,value):
    db.execute('REPLACE INTO state(owner,kind,value) VALUES(?,?,?)',
               (owner,kind,json.dumps(value,ensure_ascii=True,allow_nan=False,separators=(',',':'))))


def _verify(expected,current):
    if type(expected) is not int or expected!=current:
        raise Conflict('Data mezitím změnil jiný uživatel. Obnovte stránku a zkontrolujte poslední verzi.')


def manager(store,owner):
    with _transaction(store) as db:
        model, version = _load(db,owner)
        if model is not None:
            staff.prepare(model)
        return model, version


def initialized(store,owner):
    with _transaction(store) as db:
        return db.execute("SELECT 1 FROM state WHERE owner=? AND kind='manager'",(owner,)).fetchone() is not None


def _prepare(db, owner, current):
    flags = ('pilotRemoved', 'staffImported', 'staffMergedV1')
    before = [current.get('team', {}).get(key) for key in flags]
    backup = staff.prepare(current)
    merge = backup.pop('merge', None)
    if merge:
        db.execute("INSERT OR IGNORE INTO state(owner,kind,value) VALUES(?, 'staff-merge-backup', ?)",
                   (owner, json.dumps(merge, ensure_ascii=True, separators=(',', ':'))))
    if backup:
        # Never include the recovery record in the browser payload or ordinary views.
        db.execute("INSERT OR IGNORE INTO state(owner,kind,value) VALUES(?, 'pilot-team-backup', ?)",
                   (owner, json.dumps(backup, ensure_ascii=True, separators=(',', ':'))))
    return before != [current['team'].get(key) for key in flags]


def persist(store,owner,revision,payload,views,*,actor=None):
    with _transaction(store,True) as db:
        current,version=_load(db,owner)
        _verify(revision,version)
        # Reject saves from pre-migration tabs. A reload will obtain the clean roster.
        team = payload.get('team') or {}
        migrated = current is not None and _prepare(db, owner, current)
        expected = current['team'] if current is not None else staff.initial()
        if (not team.get('pilotRemoved') or any(expected.get(flag) and not team.get(flag)
                                                for flag in ('staffImported', 'staffMergedV1'))):
            raise Conflict('Seznam zaměstnanců se změnil. Obnovte stránku.')
        supplier_orders.ensure_preserved(current,payload)
        shared_ops.prepare_stock(current,payload,actor if actor is not None else owner)
        if migrated or current!=payload:
            _put(db,owner,'manager',payload)
            version+=1
            _put(db,owner,'revision',version)
        # Staff views are always derived from the validated model by read().
        # Keep legacy entries untouched, but never store duplicate HTML.
        return version


def _handler(mod):
    if mod in ('stock','devices','tasks','project'):return shared_ops
    if mod in ('leave','team'):return shared_team
    if mod in ('agenda','shifts'):return shared_shifts
    raise ValueError('Neznámý oddíl.')


def read(store,owner,mod,edit):
    current,revision=manager(store,owner)
    result=dict(edit=edit,revision=revision,data=None)
    if current is None:return result
    result['data']=_handler(mod).read(current,mod,edit)
    if mod=='agenda':
        result['notices']=sorted(current.get('scheduleNotices',[]),key=lambda x:x['date'])
    return result


# Notices are operational flags for the team only, never patient data or visit edits.
KINDS={'meeting','training','service','limited','closed'}
def _agenda(current,action):
    rows=current.setdefault('scheduleNotices',[])
    if set(action)=={'remove'} and type(action['remove']) is str:
        for i,row in enumerate(rows):
            if row['id']==action['remove']:
                rows.pop(i)
                return
        raise ValueError('Upozornění už není v programu.')
    if (set(action)!={'date','kind'} or type(action['date']) is not str
            or not re.fullmatch(r'20\d{2}-\d\d-\d\d',action['date'])
            or type(action['kind']) is not str or action['kind'] not in KINDS):
        raise ValueError('Zvolte platný den a druh upozornění.')
    try:date.fromisoformat(action['date'])
    except ValueError:raise ValueError('Neplatný den v kalendáři.') from None
    if len(rows)>=100:raise ValueError('Nejprve smažte starší upozornění.')
    if any(row['date']==action['date'] and row['kind']==action['kind'] for row in rows):
        raise ValueError('Toto upozornění už v programu je.')
    rows.append(dict(id=secrets.token_hex(10),**action))


def edit_module(store,owner,actor,mod,revision,action):
    if type(action) is not dict:raise ValueError('Zkontrolujte vyplněné údaje.')
    handler=_handler(mod)
    with _transaction(store,True) as db:
        current,version=_load(db,owner)
        _verify(revision,version)
        if current is None:raise ValueError('Správce musí nejdřív otevřít Vedení kliniky.')
        _prepare(db, owner, current)
        if mod=='agenda':_agenda(current,action)
        elif mod=='stock':shared_ops.change(current,mod,action,actor=actor)
        else:handler.change(current,mod,action)
        _put(db,owner,'manager',current)
        _put(db,owner,'revision',version+1)
        # No client-submitted markup is used to serve staff views.
        db.execute("DELETE FROM state WHERE owner=0")
        db.execute("""CREATE TABLE IF NOT EXISTS operational_log
                      (version INTEGER PRIMARY KEY,stamp INTEGER,actor INTEGER,module TEXT)""")
        db.execute("INSERT INTO operational_log VALUES(?,?,?,?)",(version+1,int(time.time()),actor,mod))
        return version+1


def daily_view(store, owner, options, *, action=None, expected=None, day_hint=None):
    """Use a separate state record so older manager tabs cannot overwrite flags."""
    import daily
    day = shared_shifts.today()
    with _transaction(store, action is not None) as db:
        model, _ = _load(db, owner)
        record = db.execute("SELECT value FROM state WHERE owner=? AND kind='daily'", (owner,)).fetchone()
        stored = json.loads(record[0]) if record else {'version': 0, 'rows': []}
        if model is not None:
            staff.prepare(model)
        if action is not None:
            if day_hint != day.isoformat():
                raise Conflict('Den se změnil. Obnovte dnešní přehled.')
            if model is None:
                raise ValueError('Správce musí nejdřív otevřít Vedení kliniky.')
            _verify(expected, stored['version'])
            daily.change(model, stored['rows'], day, action)
            stored['version'] += 1
            _put(db, owner, 'daily', stored)
        return {'revision': stored['version'],
                **daily.project(model, stored['rows'], day, **options)}


def change_supplier_order(store,owner,actor,revision,action):
    with _transaction(store,True) as db:
        current,version=_load(db,owner)
        if current is None:raise ValueError('Správce musí nejdřív otevřít Vedení kliniky.')
        duplicate=supplier_orders.already_applied(current,action)
        if not duplicate:
            _verify(revision,version)
            _prepare(db,owner,current)
            supplier_orders.apply(current,action,actor)
            _put(db,owner,'manager',current)
            version+=1
            _put(db,owner,'revision',version)
        return dict(ok=True,duplicate=duplicate,revision=version,orders=supplier_orders.orders(current),
                    cart=current.get('purchaseCart',[]),stock=current.get('ops',{}).get('stock',[]))
