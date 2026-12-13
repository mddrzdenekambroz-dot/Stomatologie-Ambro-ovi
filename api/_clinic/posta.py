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


def validate(payload, person):
    check(isinstance(payload, dict) and set(payload) == {'name','month','csv','body','reportId'})
    check(all(isinstance(v, str) for v in payload.values()))
    check(single_line(payload['name'], 100) and single_line(payload['reportId'], 128))
    check(not person['name'] or person['name'].strip() == payload['name'].strip(),
          'Jméno neodpovídá přidělenému odkazu.')
    check(re.fullmatch(r'(?:19|20|21)\d{2}-(?:0[1-9]|1[0-2])', payload['month']))
    for k, limit in [('body',50000), ('csv',100000)]:
        text = payload[k]
        check(text.strip() and len(text) <= limit and not re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', text))
        text.encode('utf-8')
    table = list(csv.reader(io.StringIO(payload['csv'].lstrip('\ufeff')), delimiter=';', strict=True))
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
    for row in table:
        for field in row:
            # Positive / negative numbers are permitted, spreadsheet formulas are not.
            clean = field.lstrip()
            check(not clean.startswith(('=', '+', '-', '@')) or
                  re.fullmatch(r'[-+](?:\d+(?:[.,:]\d+)?(?: h)?)?', clean),
                  'V tabulce je nepovolený začátek buňky. Zkontrolujte texty.')


def message(cfg, p):
    msg = EmailMessage(policy=SMTP)
    msg['From'] = cfg['sender']
    msg['To'], msg['Cc'] = TO, COPY
    msg['Subject'] = 'Docházka · ' + p['name'] + ' · ' + p['month']
    msg['Date'] = formatdate(localtime=True)
    msg['Message-ID'] = make_msgid(domain=cfg['sender'].split('@')[-1])
    msg.set_content(p['body'], charset='utf-8', cte='base64')
    data = ('\ufeff' + p['csv'].lstrip('\ufeff')).encode('utf-8')
    msg.add_attachment(data, maintype='text', subtype='csv',
                       filename='Dochazka-' + p['month'] + '.csv',
                       params={'charset':'utf-8'})
    return msg


def deliver(app, token, p):
    """Do not issue DATA until the SMTP server has accepted BOTH recipients."""
    cfg = app.cfg
    check(cfg.get('smtp_host'), 'Přímé odesílání není nastavené.', 503)
    digest = lambda s: hmac.new(app.secret, s.encode(), 'sha256').hexdigest()
    receipt = digest(token + '\n' + p['reportId'])
    stamp = digest(json.dumps(p, sort_keys=True))
    with DBLOCK, sqlite3.connect(app.database) as db:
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
        context = ssl.create_default_context()
        smtp = None
        try:
            args = cfg['smtp_host'], int(cfg['smtp_port'])
            if cfg['security'] == 'ssl':
                smtp = smtplib.SMTP_SSL(*args, timeout=20, context=context)
            elif cfg['security'] == 'starttls':
                smtp = smtplib.SMTP(*args, timeout=20)
                smtp.ehlo()
                smtp.starttls(context=context)
            else:
                raise Problem(UNAVAILABLE, 503)
            smtp.ehlo()
            smtp.login(cfg['login'], cfg['password'])
            check(smtp.mail(cfg['sender'])[0] == 250, UNAVAILABLE, 502)
            for address in (TO, COPY):
                if smtp.rcpt(address)[0] not in (250, 251):
                    smtp.rset()
                    raise Problem('Server nepřijal obě adresy. Výkaz nebyl odeslán.', 502)
            # A crash or lost response after DATA requires manual review, never blind retries.
            db.execute("INSERT INTO reports VALUES (?,?,?,?,'pending',CURRENT_TIMESTAMP)",
                       (receipt, stamp, employee, str(msg['Message-ID'])))
            db.commit()
            try:
                status, _ = smtp.data(wire)
            except smtplib.SMTPDataError as ex:
                status = ex.smtp_code
            except OSError:
                raise Problem(UNCERTAIN, 503) from None
            if status != 250:
                db.execute('DELETE FROM reports WHERE receipt=?', (receipt,))
                db.commit()
                raise Problem('Poštovní server výkaz nepřijal. Ověřte nastavení pošty.', 502)
            db.execute("UPDATE reports SET state='ok' WHERE receipt=?", (receipt,))
            db.commit()
        except OSError:
            raise Problem(UNAVAILABLE, 502) from None
        finally:
            if smtp:
                smtp.close()


