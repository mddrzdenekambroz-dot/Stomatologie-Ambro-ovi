"""Shared access, clock and SQLite transaction for team workflows."""
from contextlib import closing
from datetime import datetime
from functools import lru_cache
import io
import sqlite3
import time
from zoneinfo import ZoneInfo

from collaboration import check, visible
import ops_board
import ops_checks
import ops_incidents
import ops_leave
import ops_photos

SCREENS = {
    'nastenka': ('board', ops_board),
    'predavky': ('incidents', ops_incidents),
    'zavady': ('incidents', ops_incidents),
    'volno': ('leave_requests', ops_leave),
    'kontroly': ('checks', ops_checks),
}
PRAGUE = ZoneInfo('Europe/Prague')


class Context:
    def __init__(self, db, user, owner, active, now, screen, data=None, emit=None):
        self.db = db
        self.user = user
        self.owner = owner
        self.active = active
        self.now = now
        self.screen = screen
        self.uid = user['id']
        self.admin = bool(user['admin'])
        self.today = datetime.fromtimestamp(now, PRAGUE).date().isoformat()
        self.post = data is not None
        self.data = {} if data is None else data
        self.emit = emit

    def can(self, permission):
        return self.admin or permission in self.user['permissions']


def _summary(db, user, owner, active, now):
    counts, alerts = {}, []
    visited = set()
    for screen, (permission, feature) in SCREENS.items():
        if feature in visited or not visible(user, permission):
            continue
        visited.add(feature)
        eligible = {i: p for i, p in active.items() if visible(p, permission)}
        c = Context(db, user, owner, eligible, now, '')
        counts.update(feature.summary(c))
        if feature is ops_incidents:
            alerts.extend(sorted(feature.overdue_screens(c)))
        if feature is ops_board and c.uid in feature.overdue(c):
            alerts.append(permission)
    return dict(counts=counts, alerts=alerts)


def handle(store, auth, user, screen, data=None, *, photo=None, emit=None):
    check(type(screen) is str and screen in (*SCREENS, 'summary'), 'Neznámá část portálu.')
    check(data is None or type(data) is dict)
    people = {u['id']: u for u in auth.users() if u['status']=='active'}
    check(people.get(user['id']) == user, 'Oprávnění se změnila. Obnovte stránku.', 403)
    owner = auth.owner_id()
    now = int(time.time())
    with closing(sqlite3.connect(store.path, timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('BEGIN IMMEDIATE' if data is not None else 'BEGIN')
        if screen == 'summary':
            check(data is None and photo is None)
            return _summary(db, user, owner, people, now)
        permission, feature = SCREENS[screen]
        check(visible(user, permission), 'K této části nemáte přístup.', 403)
        active = {i: p for i,p in people.items() if visible(p, permission)}
        c = Context(db, user, owner, active, now, screen, data, emit)
        if photo is not None:
            check(data is None and feature is ops_incidents and ops_incidents.photo_allowed(c, photo),
                  'Fotografie není dostupná.', 404)
            return ops_photos.read(c, photo)
        result = feature.handle(c)
        if c.post:
            size = db.execute('PRAGMA page_count').fetchone()[0]*db.execute('PRAGMA page_size').fetchone()[0]
            check(size < 20*1024*1024, 'Prostor pro týmová data je plný. Kontaktujte správce.', 507)
        return result


@lru_cache(maxsize=12)
def room_qr(origin, room):
    """Fixed clinic URL. Never embed credentials, employee IDs or patient data."""
    import qrcode
    check(type(room) is int and 1 <= room <= 6)
    tag = qrcode.QRCode(box_size=8, border=4, error_correction=qrcode.constants.ERROR_CORRECT_M)
    tag.add_data(f'{origin}/#kontroly/{room}')
    tag.make(fit=True)
    stream = io.BytesIO()
    tag.make_image().save(stream, format='PNG')
    return stream.getvalue()
