"""Private, opt-in reminders. Only one Web Push reservation per account, day and topic."""
from contextlib import closing
from datetime import datetime, timezone
import hmac
import json
import os
import sqlite3
from zoneinfo import ZoneInfo

from auth import ProfileConflict
import attendance_reminder
from shared_shifts import holidays

PRAGUE = ZoneInfo('Europe/Prague')
# One daily run per slot in vercel.json. Prague observes daylight saving time.
SLOTS = {'morning': 7, 'afternoon': 15}
ROUTES = {'/api/reminders/' + name: name for name in SLOTS}
KINDS = ('attendance', 'lunch')


def authorized(header):
    key = os.getenv('CRON_SECRET', '')
    return bool(key and isinstance(header, str) and
                hmac.compare_digest(header.encode(), ('Bearer ' + key).encode()))


def _defaults():
    return dict(attendance=dict(enabled=False, push=False, days=[1, 2, 3, 4, 5], slot='afternoon'),
                lunch=dict(enabled=False, push=False, days=[4], slot='morning'))


def _slots():
    now = datetime.now(timezone.utc)
    result = {}
    for key, hour in SLOTS.items():
        local = now.replace(hour=hour).astimezone(PRAGUE).hour
        result[key] = ('Ráno' if key == 'morning' else 'Odpoledne') + f' · {local}:00–{local+1}:00'
    return result


def _schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS personal_reminders(
        uid INTEGER PRIMARY KEY, prefs TEXT NOT NULL, dismissed TEXT NOT NULL, pushed TEXT NOT NULL)""")


def _exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='personal_reminders'").fetchone()


def _get(db, uid):
    if _exists(db):
        row = db.execute('SELECT prefs,dismissed,pushed FROM personal_reminders WHERE uid=?', (uid,)).fetchone()
        if row:
            return tuple(json.loads(s) for s in row)
    return _defaults(), {}, {}


def _can_attend(user):
    return user['admin'] or 'attendance' in user['permissions']


def _due(app, user, prefs, dismissed, now):
    if user['status'] != 'active':
        return []
    day = now.astimezone(PRAGUE).date()
    if day.isoweekday() > 5 or day in holidays(day.year):
        return []
    result = []
    for key, opt in prefs.items():
        if not opt['enabled'] or day.isoweekday() not in opt['days'] or dismissed.get(key) == day.isoformat():
            continue
        if now < datetime(day.year, day.month, day.day, SLOTS[opt['slot']], tzinfo=timezone.utc):
            continue
        if key == 'attendance' and (not _can_attend(user) or not attendance_reminder.needed(app, user['id'], day)):
            continue
        result.append(dict(kind=key, day=day.isoformat()))
    return result


def due(app, user, db, now=None):
    prefs, dismissed, _ = _get(db, user['id'])
    return _due(app, user, prefs, dismissed, now or datetime.now(timezone.utc))


def _validate(prefs):
    if type(prefs) is not dict or set(prefs) != set(KINDS):
        raise ValueError('Zkontrolujte volby připomínek.')
    for opt in prefs.values():
        if (type(opt) is not dict or set(opt) != {'enabled', 'push', 'slot', 'days'}
                or type(opt['enabled']) is not bool or type(opt['push']) is not bool
                or type(opt['slot']) is not str or opt['slot'] not in SLOTS
                or (opt['push'] and not opt['enabled'])):
            raise ValueError('Zkontrolujte nastavení připomínky.')
        days = opt['days']
        if (type(days) is not list or (opt['enabled'] and not days)
                or any(type(d) is not int or not 1 <= d <= 5 for d in days) or len(set(days)) != len(days)):
            raise ValueError('Zvolte pracovní dny pro připomínku.')


def _devices(db, uid):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='notice_device'").fetchone():
        return []
    return db.execute('SELECT device,data FROM notice_device WHERE person=?', (uid,)).fetchall()


def profile(app, user, fields=None):
    """The session is checked by the route, including the account on stale tabs."""
    uid = user['id']
    ready = bool(getattr(app, 'notice_push', None) and getattr(app, 'notice_box', None)
                 and (not getattr(app, 'online', False) or os.getenv('CRON_SECRET')))
    now = datetime.now(timezone.utc)
    with closing(sqlite3.connect(app.data.path, timeout=5)) as db, db:
        if fields is not None:
            db.execute('BEGIN IMMEDIATE')
            _schema(db)
        devices = len(_devices(db, uid))
        prefs, dismissed, pushed = _get(db, uid)
        if fields is not None:
            if fields.get('action') == 'settings' and set(fields) == {'uid', 'action', 'previous', 'prefs'}:
                updated = fields['prefs']
                _validate(updated)
                if prefs != fields['previous']:
                    raise ProfileConflict('Nastavení se mezitím změnilo. Obnovte profil.')
                for key in KINDS:
                    if updated[key] == prefs[key]:
                        continue
                    if key == 'attendance' and not _can_attend(user) and updated[key]['enabled']:
                        raise ValueError('Nejprve požádejte o přístup k docházce.')
                    if updated[key]['push'] and not (devices and ready):
                        raise ValueError('Nejprve připojte telefon k upozorněním.')
                prefs = updated
            elif fields.get('action') == 'dismiss' and set(fields) == {'uid', 'action', 'day', 'kind'}:
                if fields['kind'] not in KINDS or fields['day'] != now.astimezone(PRAGUE).date().isoformat():
                    raise ValueError('Tato připomínka už není aktuální.')
                dismissed[fields['kind']] = fields['day']
            else:
                raise ValueError('Neplatná změna profilu.')
            db.execute('REPLACE INTO personal_reminders VALUES(?,?,?,?)',
                       (uid, json.dumps(prefs), json.dumps(dismissed), json.dumps(pushed)))
        return dict(prefs=prefs, canAttendance=_can_attend(user), slots=_slots(), devices=devices,
                    pushAvailable=ready, due=_due(app, user, prefs, dismissed, now))


def reserve(app, slot, now=None):
    """Reserve inside a write transaction. The caller must commit cloud storage before sending."""
    import notices
    now = now or datetime.now(timezone.utc)
    if (slot not in SLOTS or now.astimezone(timezone.utc).hour != SLOTS[slot]
            or not app.notice_push or not app.notice_box):
        return []
    pending = []
    with closing(sqlite3.connect(app.data.path, timeout=5)) as db, db:
        if not _exists(db):
            return []
        db.execute('BEGIN IMMEDIATE')
        for user in app.auth.users():
            uid = user['id']
            prefs, dismissed, pushed = _get(db, uid)
            if not any(o['push'] and o['slot'] == slot for o in prefs.values()):
                continue
            devices = _devices(db, uid)
            if not devices:
                continue
            for event in _due(app, user, prefs, dismissed, now):
                key, day = event['kind'], event['day']
                if prefs[key]['slot'] != slot or not prefs[key]['push'] or pushed.get(key) == day:
                    continue
                pushed[key] = day
                db.execute('UPDATE personal_reminders SET pushed=? WHERE uid=?', (json.dumps(pushed), uid))
                message = notices.payload(key)
                pending.extend((uid, device, blob, message) for device, blob in devices)
    return pending


def run_local(app, stopped):
    import notices
    last = None
    while not stopped.is_set():
        now = datetime.now(timezone.utc)
        slot = next((name for name, hour in SLOTS.items() if hour == now.hour), None)
        if slot and last != (now.date(), slot):
            try:
                pending = reserve(app, slot, now)
                last = (now.date(), slot)
                if pending:
                    notices.deliver(app, pending)
            except Exception:
                print('Portal: kontrolu připomínek se nepodařilo dokončit.', flush=True)
        stopped.wait(60)
