"""Private intranet attendance forms for Stomatologie Ambrožovi. Python 3.11+."""
from __future__ import annotations

import csv
import calendar
import getpass
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import smtplib
import sqlite3
import ssl
import threading
import unicodedata
import attendance_pdf
from auth import _email as account_email
from datetime import date
from shared_shifts import holidays
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import formatdate, make_msgid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TO = 'ucetni@example.invalid'
COPY = 'vedeni@example.invalid'
SEED = 'const profileSeed={"id":"custom","name":"","role":""};'
FLAG = 'const LOCAL_SEND=false;'
MAX_REQUEST = 512 * 1024
UNCERTAIN = ('Přijetí zprávy není potvrzené. Neodesílejte ji znovu, dokud správce '
             'nezkontroluje poštovní server a stav výkazu.')
UNAVAILABLE = 'Odeslání se nezdařilo. Zkontrolujte s vaším správcem nastavení pošty.'
DBLOCK = threading.Lock()


class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def check(ok, message='Zkontrolujte vyplněné údaje výkazu.', status=400):
    if not ok:
        raise Problem(message, status)


def single_line(text, limit):
    return (isinstance(text, str) and 0 < len(text) <= limit and text.strip() and
            text.isprintable())


HALF_HOUR = ('Obnovte stránku docházky a zkontrolujte výkaz. Časy i délky zadávejte '
             'po 30 minutách. Oběd během směny se započítává automaticky.')


def _minutes(text, *, clock=False, decimal=False):
    """Canonical daily values from report.js, evaluated as integer minutes."""
    fmt = (r'([0-9]{2}):(00|30)' if clock else r'([0-9]{1,2}),(00|50)' if decimal
           else r'([0-9]{1,2}):(00|30)')
    match = re.fullmatch(fmt, text)
    check(match, HALF_HOUR)
    n = 60 * int(match[1]) + (30 if match[2] != '00' else 0)
    check(n < 1440 if clock else n <= 1440, HALF_HOUR)
    return n


def _hm(minutes):
    return f'{minutes//60}:{minutes%60:02}'


def _decimal(minutes):
    return f'{minutes//60},' + ('50' if minutes % 60 else '00')


def _verify_hours(table, body, year, month):
    """Recompute payroll totals from the daily entries, including the lunch overlap once."""
    check(table[0][5:21] == [
        'Svátek', 'Stav', 'Od', 'Do', 'Od 2', 'Do 2', 'Oběd', 'Další pauza', 'Plán',
        'Odpracováno včetně oběda', 'Odpracováno včetně oběda (h desetinně)',
        'Práce ve svátek', 'Víkend', 'Nad plán (odhad přesčasu)', 'Vykázaný přesčas', 'Kontrola'
    ], HALF_HOUR)
    # Each total is keyed by the corresponding CSV column. All values are minutes.
    totals = [0] * 28
    weekdays = ('Pondělí','Úterý','Středa','Čtvrtek','Pátek','Sobota','Neděle')
    absence = {'Svátek': 24, 'Dovolená': 25, 'Náhradní volno': 26, 'Nemoc': 27, 'Volno': 27, 'Jiné': 27}
    partial_columns = {'Dovolená': 25, 'Náhradní volno': 26, 'Placené volno': 27, 'Neplacené volno': None}
    for day, row in enumerate(table[1:-1], 1):
        on = date(year, month, day)
        name = holidays(year).get(on)
        holiday = bool(name) and not (year < 2016 and name == 'Velký pátek')
        check(row[4] == weekdays[on.weekday()] and bool(row[5]) == holiday,
              'Nesouhlasí den v týdnu nebo svátek. Obnovte stránku docházky.')
        plan = _minutes(row[13]) if row[13] else None
        totals[13] += plan or 0
        status = row[6]
        if status != 'Práce':
            check(status in (*absence, 'Bez zápisu', 'Neplacené volno') and not any(row[7:13]+row[14:20]+[row[23]])
                  and row[21] == status, HALF_HOUR)
            check(status != 'Svátek' or holiday, HALF_HOUR)
            check(status not in ('Dovolená','Svátek') or row[22] or status == 'Svátek' and row[20] == 'Bez zápisu',
                  'Doplňte hodiny dovolené nebo svátku.')
            for col in range(24,28):
                check(row[col] == (row[22] if col == absence.get(status) else ''), HALF_HOUR)
            if status == 'Neplacené volno':
                check(row[22] == _decimal(0), 'Za neplacené volno se započítává 0 hodin.')
            elif row[22]:
                check(status in absence, HALF_HOUR)
                hours = _minutes(row[22], decimal=True)
                totals[22] += hours
                totals[absence[status]] += hours
            continue
        previous = gross = lunch = 0
        spans = []
        for col in (7,9):
            start, end = row[col:col+2]
            if col == 9 and not start and not end:
                break
            a, b = _minutes(start, clock=True), _minutes(end, clock=True)
            check(previous <= a < b, 'Zkontrolujte pořadí časů ve směně.')
            previous = b
            gross += b - a
            lunch += max(0, min(b, 780) - max(a, 720))
            spans.append(start+'–'+end)
        extra, overtime = _minutes(row[12]), _minutes(row[19])
        worked = gross - extra
        check(worked >= lunch and overtime <= worked, 'Zkontrolujte délku další pauzy a přesčasu.')
        above = max(0, worked-plan) if plan is not None else 0
        holiday_work, weekend_work = worked if holiday else 0, worked if on.weekday()>=5 else 0
        detail = ' / '.join(spans)
        credited = worked
        credits = ['', '', '', '']
        if ' · ' in row[21]:
            suffix = row[21].removesuffix(' (svátek)').partition(' · ')[2]
            label, _, duration = suffix.rpartition(' ')
            check(label in partial_columns, HALF_HOUR)
            leave = _minutes(duration)
            check(leave > 0 and worked > 0 and gross + leave <= 1440, HALF_HOUR)
            detail += ' · ' + label + ' ' + _hm(leave)
            column = partial_columns[label]
            if column is not None:
                credited += leave
                credits[column - 24] = _decimal(leave)
                totals[column] += leave
        check(row[11] == _hm(lunch) and row[14:19] == [
            _hm(worked), _decimal(worked), _hm(holiday_work) if holiday else '',
            _hm(weekend_work) if on.weekday()>=5 else '', _hm(above) if plan is not None else ''
        ] and row[21] == detail + (' (svátek)' if holiday else '')
              and row[22:28] == [_decimal(credited), _decimal(lunch), *credits], HALF_HOUR)
        for col, value in ((11,lunch),(12,extra),(14,worked),(15,worked),(16,holiday_work),
                           (17,weekend_work),(18,above),(19,overtime),(22,credited),(23,lunch)):
            totals[col] += value
    bottom = table[-1]
    for col in (11,12,13,14,15,16,17,18,19,22,23,24,25,26,27):
        render = _decimal if col == 15 or col >= 22 else _hm
        check(bottom[col] == render(totals[col]), 'Nesouhlasí měsíční součty. Obnovte stránku a zkontrolujte výkaz.')
    start = len(table) + 5
    check(body[start:start+4] == [
        f'Odpracováno {bottom[15]} h · z toho ve svátek {_decimal(totals[16])} h a o víkendu {_decimal(totals[17])} h',
        f'Oběd zahrnutý v odpracované době {bottom[23]} h · svátek bez práce {bottom[24]} h',
        f'Dovolená {bottom[25]} h · náhradní volno {bottom[26]} h · jiné volno {bottom[27]} h',
        f'Nad plán (odhad přesčasu) {_decimal(totals[18])} h · vykázaný přesčas {_decimal(totals[19])} h'
    ], 'Nesouhlasí odpracovaná doba v příloze a zprávě. Obnovte stránku a zkontrolujte výkaz.')


def _table(payload):
    return list(csv.reader(io.StringIO(payload['csv'].lstrip('\ufeff')), delimiter=';', strict=True))


def validate(payload, person):
    check(isinstance(payload, dict) and set(payload) == {'name','month','csv','body','reportId'})
    check(all(isinstance(v, str) for v in payload.values()))
    check(single_line(payload['name'], 100) and single_line(payload['reportId'], 128))
    check(not person['name'] or person['name'].strip() == payload['name'].strip(),
          'Jméno neodpovídá přidělenému odkazu.')
    check(re.fullmatch(r'(?:19|20|21)\d{2}-(?:0[1-9]|1[0-2])', payload['month']))
    check(re.fullmatch(payload['month'].replace('-', '') + r'-[0-9A-F]{16}', payload['reportId']),
          'Neplatné číslo výkazu. Zkontrolujte vybraný měsíc.')
    for k, limit in [('body',50000), ('csv',100000)]:
        text = payload[k]
        check(text.strip() and len(text) <= limit and not re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', text))
        text.encode('utf-8')
    table = _table(payload)
    year, month = payload['month'].split('-')
    period = month + '/' + year
    count = calendar.monthrange(int(year), int(month))[1]
    check(len(table) == count + 2 and all(len(row) == 29 for row in table)
          and table[0][:5] == ['Zaměstnanec','Pozice','Měsíc','Datum','Den']
          and table[0][21:] == ['Pracovní doba nebo stav', 'Započtené hodiny',
              'Započtený oběd (h)', 'Svátek bez práce (h)', 'Dovolená (h)',
              'Náhradní volno (h)', 'Jiné započtené volno (h)', 'ID výkazu'],
          'Neplatná tabulka docházky.')
    first = payload['body'].splitlines()
    check(len(first) >= count + 7 and first[0] == 'Stomatologie Ambrožovi · Docházka za ' + period
          and first[2] == 'ID výkazu ' + payload['reportId']
          and first[4] == 'Den | Datum | Pracovní doba (od–do) | Započtené hodiny',
          'Hlavička výkazu neodpovídá formuláři.')
    role = ' '.join(person['role'].split()) or first[1].removeprefix(payload['name']+' · ')
    if not person['role'] and first[1] == payload['name']:
        role = ''
    check(first[1] == payload['name']+(' · '+role if role else ''),
          'Jméno nebo pozice neodpovídá přidělenému formuláři.')
    for day, row in enumerate(table[1:], 1):
        expected = f'{day:02d}.{month}.{year}' if day <= count else 'CELKEM'
        check(row[2:4] == [period, expected] and row[0] in (payload['name'], "'"+payload['name'])
              and row[1] in (role, "'"+role)
              and row[-1] in (payload['reportId'], "'"+payload['reportId']),
              'Nesouhlasí osoba, období nebo ID v tabulce.')
        if day <= count:
            check(first[4+day] == ' | '.join([row[4], expected, row[21], row[22] or '—']),
                  'Nesouhlasí řádek výkazu s přílohou.')
        else:
            check(first[6+count] == 'Započteno celkem '+row[22]+' h',
                  'Nesouhlasí součet hodin v příloze.')
    _verify_hours(table, first, int(year), int(month))
    for row in table:
        for field in row:
            # Positive / negative numbers are permitted, spreadsheet formulas are not.
            clean = re.sub(r'^[\s\u200b-\u200f\ufeff]+', '', field)
            check(not clean.startswith(('＝','＋','－','＠')) and '\n' not in field and '\r' not in field)
            check(not clean.startswith(('=', '+', '-', '@')) or
                  re.fullmatch(r'[-+](?:\d+(?:[.,:]\d+)?(?: h)?)?', clean),
                  'V tabulce je nepovolený začátek buňky. Zkontrolujte texty.')


from contextlib import contextmanager, closing


def recipients(cfg):
    pair = cfg.get('to', TO), cfg.get('cc', COPY)
    check(all(re.fullmatch(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}', v or '')
              and not v.lower().endswith('.invalid') for v in pair)
          and pair[0].lower() != pair[1].lower(), 'Ověřte obě adresy pro docházku.', 503)
    return pair


def gmail_config(env, *, login_only=False):
    """Fixed Gmail endpoint. Addresses are server settings, never request fields."""
    sender = env.get('ATTENDANCE_FROM', '')
    pwd = ''.join(env.get('GMAIL_APP_PASSWORD', '').split())
    cfg = dict(sender=sender, login=sender)
    if not re.fullmatch(r'[a-zA-Z0-9.]+@gmail\.com', sender):
        return {}
    if not login_only:
        cfg.update(to=env.get('ATTENDANCE_TO', ''), cc=env.get('ATTENDANCE_CC', ''))
        try:
            recipients(cfg)
        except Problem:
            return {}
    if re.fullmatch('[a-zA-Z0-9]{16}', pwd):
        cfg.update(smtp_host='smtp.gmail.com', smtp_port=465, security='ssl', password=pwd)
    return cfg


def prepare(app):
    with closing(sqlite3.connect(app.database)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS reports(receipt TEXT PRIMARY KEY,stamp TEXT,employee TEXT,message_id TEXT,state TEXT,created TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS report_period(receipt TEXT PRIMARY KEY,month TEXT NOT NULL)')
        db.execute("DELETE FROM reports WHERE created<datetime('now','-24 months')")
        db.execute('DELETE FROM report_period WHERE receipt NOT IN (SELECT receipt FROM reports)')


def summary(app, month):
    check(re.fullmatch(r'20\d{2}-(0[1-9]|1[0-2])', month or ''), 'Vyberte měsíc.')
    times = {}
    if app.database.is_file() and app.secret:
        with closing(sqlite3.connect(app.database)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='report_period'").fetchone():
                for uid, state, created in db.execute("""SELECT employee,state,created FROM reports
                        JOIN report_period USING(receipt) WHERE month=? ORDER BY created, reports.rowid""",(month,)):
                    times[uid] = dict(state=state, when=created.replace(' ','T')+'Z')
    entries = []
    for user in app.auth.users():
        key = hmac.new(app.secret, ('ucet-'+str(user['id'])).encode(), 'sha256').hexdigest() if app.secret else ''
        if key in times or (user['status']=='active' and (user['admin'] or 'submit' in user['permissions'])):
            entries.append(dict(name=user['name'], **times.get(key, dict(state='none', when=None))))
    return dict(month=month, entries=entries, configured=bool(app.cfg.get('smtp_host')),
                sender=app.cfg.get('sender',''), to=app.cfg.get('to', TO), cc=app.cfg.get('cc', COPY))


@contextmanager
def envelope(cfg, *, employee_email=None):
    check(cfg.get('smtp_host'), 'Chybí nastavení SMTP nebo heslo aplikace.', 503)
    addresses = recipients(cfg)
    # Envelope-only recipient: never include a private account address in MIME headers.
    if employee_email is not None:
        try:
            address = account_email(employee_email)
        except ValueError:
            raise Problem('Zkontrolujte e-mail ve svém profilu. Výkaz nebyl odeslán.') from None
        check(not address.lower().endswith('.invalid'), 'Zkontrolujte e-mail ve svém profilu. Výkaz nebyl odeslán.')
        if address.lower() not in {a.lower() for a in addresses}:
            addresses += (address,)
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    smtp = None
    try:
        args = cfg['smtp_host'], int(cfg['smtp_port'])
        if cfg['security'] == 'ssl':
            smtp = smtplib.SMTP_SSL(*args, timeout=9, context=context)
        elif cfg['security'] == 'starttls':
            smtp = smtplib.SMTP(*args, timeout=9)
            smtp.ehlo()
            smtp.starttls(context=context)
        else:
            raise Problem(UNAVAILABLE, 503)
        smtp.ehlo()
        smtp.login(cfg['login'], cfg['password'])
        check(smtp.mail(cfg['sender'])[0] == 250, UNAVAILABLE, 502)
        for address in addresses:
            if smtp.rcpt(address)[0] not in (250, 251):
                smtp.rset()
                raise Problem('Server nepřijal všechny adresy. Výkaz nebyl odeslán.', 502)
        yield smtp
    except smtplib.SMTPAuthenticationError:
        raise Problem('Poštovní server odmítl přihlášení. Zkontrolujte účet a heslo aplikace.', 502) from None
    except (OSError, smtplib.SMTPException):
        raise Problem(UNAVAILABLE, 502) from None
    finally:
        if smtp:
            try: smtp.close()
            except OSError: pass


def verify(cfg):
    """Check TLS, login and envelope acceptance, then cancel without sending DATA."""
    with envelope(cfg) as smtp:
        check(smtp.rset()[0] == 250, UNAVAILABLE, 502)



def message(cfg, p):
    msg = EmailMessage(policy=SMTP)
    msg['From'] = cfg['sender']
    msg['To'], msg['Cc'] = recipients(cfg)
    msg['Subject'] = 'Docházka · ' + p['name'] + ' · ' + p['month']
    msg['Date'] = formatdate(localtime=True)
    msg['Message-ID'] = make_msgid(domain=cfg['sender'].split('@')[-1])
    msg.set_content(p['body'], charset='utf-8', cte='base64')
    # Build locally from the verified rows. The caller cannot supply a PDF or file path.
    name = re.sub(r'[\u0300-\u036f]', '', unicodedata.normalize('NFD', p['name']))
    slug = re.sub('[^a-zA-Z0-9]+', '-', name).strip('-')[:64] or 'zamestnanec'
    try:
        pdf = attendance_pdf.render(p, _table(p))
        if not (pdf.startswith(b'%PDF-') and pdf.rstrip().endswith(b'%%EOF')):
            raise ValueError('PDF')
    except Exception as exc:
        raise Problem('Výkaz se nepodařilo převést do PDF. Zpráva nebyla odeslána. Kontaktujte správce.', 500) from exc
    msg.add_attachment(pdf, maintype='application', subtype='pdf',
                       filename=f"Dochazka-{p['month']}-{slug}.pdf")
    return msg


def deliver(app, token, p, *, employee_email):
    """Do not issue DATA until the SMTP server has accepted all recipients."""
    cfg = app.cfg
    check(cfg.get('smtp_host'), 'Přímé odesílání není nastavené.', 503)
    digest = lambda s: hmac.new(app.secret, s.encode(), 'sha256').hexdigest()
    receipt = digest(token + '\n' + p['reportId'])
    stamp = digest(json.dumps(p, sort_keys=True))
    with DBLOCK, closing(sqlite3.connect(app.database)) as db, db:
        item = db.execute('SELECT stamp, state FROM reports WHERE receipt=?', (receipt,)).fetchone()
        if item:
            check(item[0] == stamp, 'Číslo již bylo použito. Zkontrolujte poslední verzi výkazu.', 409)
            check(item[1] == 'ok', UNCERTAIN, 409)
            return
        employee = digest(token)
        attempts = db.execute("SELECT COUNT(*) FROM reports WHERE employee=? "
                              "AND created >= datetime('now','-1 hour')", (employee,)).fetchone()[0]
        check(attempts < 10, 'Byl dosažen hodinový limit výkazů. Obraťte se na správce.', 429)
        msg = message(cfg, p)
        wire = msg.as_bytes()
        check(employee_email, 'Doplňte e-mail ve svém profilu. Výkaz nebyl odeslán.')
        with envelope(cfg, employee_email=employee_email) as smtp:
            # A crash or lost response after DATA requires manual review, never blind retries.
            db.execute("INSERT INTO reports VALUES (?,?,?,?,'pending',CURRENT_TIMESTAMP)",
                       (receipt, stamp, employee, str(msg['Message-ID'])))
            db.execute("INSERT INTO report_period VALUES (?,?)", (receipt,p['month']))
            db.commit()
            if hasattr(app, 'reserve_report'):
                app.reserve_report()
            try:
                status, _ = smtp.data(wire)
            except smtplib.SMTPDataError as ex:
                status = ex.smtp_code
            except (OSError, smtplib.SMTPException):
                raise Problem(UNCERTAIN, 503) from None
            if hasattr(app, 'finalize_report'):
                app.finalize_report(receipt,stamp,status == 250)
                check(status == 250,'Poštovní server výkaz nepřijal. Ověřte nastavení pošty.',502)
                return
            if status != 250:
                db.execute('DELETE FROM reports WHERE receipt=?', (receipt,))
                db.execute('DELETE FROM report_period WHERE receipt=?', (receipt,))
                db.commit()
                raise Problem('Poštovní server výkaz nepřijal. Ověřte nastavení pošty.', 502)
            db.execute("UPDATE reports SET state='ok' WHERE receipt=?", (receipt,))
            db.commit()
