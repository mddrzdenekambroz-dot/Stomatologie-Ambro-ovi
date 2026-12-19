"""Team announcements with a fixed audience for required acknowledgements."""
import re
from collaboration import check, number, text, visible

DAY = 86400
MAX_ACTIVE = 50
ARCHIVE = 50


def _ensure(db):
    db.execute("""CREATE TABLE IF NOT EXISTS ops_board (
        id INTEGER PRIMARY KEY, author INTEGER NOT NULL, by_name TEXT NOT NULL,
        title TEXT NOT NULL, body TEXT NOT NULL, urgent INTEGER NOT NULL, required INTEGER NOT NULL,
        published INTEGER NOT NULL, archived INTEGER, archived_by INTEGER,
        nonce TEXT NOT NULL, UNIQUE(author, nonce))""")
    db.execute("""CREATE TABLE IF NOT EXISTS ops_board_receipt (
        post INTEGER REFERENCES ops_board(id), recipient INTEGER NOT NULL, name TEXT NOT NULL,
        confirmed INTEGER, PRIMARY KEY(post,recipient))""")


def _allowed(person):
    return visible(person, 'board')


def overdue(c):
    """IDs only. Notification callers do not need access to the posts or receipts."""
    _ensure(c.db)
    rows = c.db.execute("""SELECT DISTINCT r.recipient FROM ops_board_receipt r
        JOIN ops_board b ON b.id=r.post WHERE r.confirmed IS NULL
        AND b.archived IS NULL AND b.published<=?""", (c.now - DAY,))
    return {uid for uid, in rows if uid in c.active and _allowed(c.active[uid])}


def summary(c):
    if not _allowed(c.user):
        return {'nastenka': 0}
    _ensure(c.db)
    count = c.db.execute("""SELECT count(*) FROM ops_board_receipt r
        JOIN ops_board b ON b.id=r.post WHERE r.recipient=? AND r.confirmed IS NULL
        AND b.archived IS NULL""", (c.uid,)).fetchone()[0]
    return {'nastenka': count}


def _publish(c, audience):
    d = c.data
    check(c.admin, 'Oznámení může zveřejnit jen správce.', 403)
    check(set(d) == {'action', 'title', 'body', 'urgent', 'required', 'nonce'})
    check(type(d['urgent']) is bool and type(d['required']) is bool)
    check(type(d['nonce']) is str and re.fullmatch('[a-f0-9]{32}', d['nonce']))
    content = (text(d['title'], 120), text(d['body'], 2000, multi=True), d['urgent'], d['required'])
    prior = c.db.execute("""SELECT title,body,urgent,required FROM ops_board
        WHERE author=? AND nonce=?""", (c.uid, d['nonce'])).fetchone()
    if prior:
        check(tuple(prior) == content, 'Původní oznámení už je uložené. Obnovte nástěnku.', 409)
        return
    check(not d['required'] or audience, 'Nyní nemá kdo potvrdit přečtení. Vypněte požadavek na potvrzení.')
    check(c.db.execute('SELECT count(*) FROM ops_board WHERE archived IS NULL').fetchone()[0] < MAX_ACTIVE,
          'Nástěnka je plná. Přesuňte starší oznámení do archivu.')
    post = c.db.execute("""INSERT INTO ops_board
        (author,by_name,title,body,urgent,required,published,nonce) VALUES(?,?,?,?,?,?,?,?)""",
        (c.uid, c.user['name'], *content, c.now, d['nonce'])).lastrowid
    # An employee joining later can read current notices without inheriting historical obligations.
    if d['required']:
        c.db.executemany('INSERT INTO ops_board_receipt (post,recipient,name) VALUES(?,?,?)',
                         [(post, uid, name) for uid, name in audience.items()])


def _change(c, audience):
    d = c.data
    if d.get('action') == 'publish':
        return _publish(c, audience)
    check(set(d) == {'action', 'id'} and d['action'] in ('archive', 'confirm'))
    post = number(d['id'])
    if d['action'] == 'archive':
        check(c.admin, 'Archivovat může jen správce.', 403)
        check(c.db.execute('SELECT 1 FROM ops_board WHERE id=?', (post,)).fetchone(),
              'Oznámení nebylo nalezeno.', 404)
        c.db.execute("""UPDATE ops_board SET archived=?, archived_by=?
                     WHERE id=? AND archived IS NULL""", (c.now, c.uid, post))
        return
    check(c.db.execute('SELECT 1 FROM ops_board WHERE id=? AND archived IS NULL', (post,)).fetchone(),
          'Oznámení už není na nástěnce. Obnovte přehled.', 409)
    changed = c.db.execute("""UPDATE ops_board_receipt SET confirmed=COALESCE(confirmed,?)
        WHERE post=? AND recipient=?""", (c.now, post, c.uid))
    check(changed.rowcount, 'U tohoto oznámení se vaše potvrzení nevyžaduje.', 403)


def handle(c):
    check(_allowed(c.user), 'K nástěnce nemáte přístup.', 403)
    _ensure(c.db)
    audience = {uid: person['name'] for uid, person in c.active.items()
                if uid != c.uid and _allowed(person)}
    if c.post:
        _change(c, audience)
    rows = c.db.execute("""SELECT b.*,r.recipient,r.confirmed FROM ops_board b
        LEFT JOIN ops_board_receipt r ON r.post=b.id AND r.recipient=?
        WHERE b.archived IS NULL ORDER BY b.urgent DESC,
        (r.recipient IS NOT NULL AND r.confirmed IS NULL) DESC, b.id DESC""", (c.uid,)).fetchall()
    if c.admin:
        rows.extend(c.db.execute("""SELECT *,NULL AS recipient,NULL AS confirmed FROM ops_board
            WHERE archived IS NOT NULL ORDER BY archived DESC,id DESC LIMIT ?""", (ARCHIVE,)))
    items = []
    for row in rows:
        pending = row['recipient'] is not None and row['confirmed'] is None
        item = dict(id=row['id'], author=row['by_name'], title=row['title'], body=row['body'],
                    published=row['published'], urgent=bool(row['urgent']), archived=row['archived'],
                    pending=pending, confirmed=row['confirmed'], overdue=pending and row['published'] <= c.now - DAY)
        if c.admin and row['required']:
            item['receipts'] = [
                dict(name=name, confirmed=at, available=uid in c.active and _allowed(c.active[uid]))
                for uid, name, at in c.db.execute("""SELECT recipient,name,confirmed FROM ops_board_receipt
                    WHERE post=? ORDER BY confirmed IS NOT NULL, name, recipient""", (row['id'],))]
        items.append(item)
    return dict(items=items, admin=c.admin, audience=len(audience) if c.admin else None,
                archiveLimit=ARCHIVE)
