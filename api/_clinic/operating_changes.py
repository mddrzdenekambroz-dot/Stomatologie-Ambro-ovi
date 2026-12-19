"""Private, revisioned holiday operating changes and manual publication previews."""

from contextlib import closing
from datetime import date
from html import escape
import json
import re
import secrets
import sqlite3

from access import Conflict

KEY = 'operating-changes'
MAX_DRAFTS = 24
MAX_ENTRIES = 16
SERVICES = {'dental': 'Stomatologie', 'hygiene': 'Dentální hygiena'}
KINDS = {'closed': 'Neordinujeme', 'limited': 'Upravená ordinační doba', 'cover': 'Zástup'}
_ID = re.compile(r'[a-f0-9]{24}')
_DATE = re.compile(r'20[2-9][0-9]-[0-9]{2}-[0-9]{2}')
_TIME = re.compile(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]')


def _load(db, owner):
    value = db.execute('SELECT value FROM state WHERE owner=? AND kind=?', (owner, KEY)).fetchone()
    return json.loads(value[0]) if value else {'revision': 0, 'drafts': []}


def read(store, owner):
    with closing(sqlite3.connect(store.path, timeout=10)) as db:
        return _load(db, owner)


def _line(value, label, limit, required=False):
    if (type(value) is not str or len(value) > limit or (value and not value.isprintable())):
        raise ValueError(f'{label}: zadejte jeden řádek, nejvýše {limit} znaků.')
    value = ' '.join(value.split())
    if required and not value:
        raise ValueError(f'{label}: doplňte údaj.')
    return value


def _phone(value):
    phone = _line(value, 'Telefon ordinace', 24)
    if not phone:
        return ''
    digits = phone.replace(' ', '')
    if not re.fullmatch(r'(?:\+420)?[0-9]{9}', digits):
        raise ValueError('Telefon ordinace: zadejte 9 číslic (případně s předvolbou +420).')
    prefix = '+420 ' if digits.startswith('+420') else ''
    return prefix + ' '.join(digits[i:i + 3] for i in range(len(digits) - 9, len(digits), 3))


def _entry(raw, number):
    if type(raw) is not dict or set(raw) != {'date', 'service', 'kind', 'start', 'end', 'provider', 'place', 'phone'}:
        raise ValueError('Neplatný řádek rozpisu.')
    day, service, kind = (raw[k] for k in ('date', 'service', 'kind'))
    if type(day) is not str or not _DATE.fullmatch(day):
        raise ValueError(f'Termín {number}: zadejte datum v letech 2020–2099.')
    try:
        date.fromisoformat(day)
    except ValueError:
        raise ValueError(f'Termín {number}: zadejte platné datum.') from None
    if type(service) is not str or service not in SERVICES or type(kind) is not str or kind not in KINDS:
        raise ValueError(f'Termín {number}: zvolte službu a druh změny.')
    result = dict(date=day, service=service, kind=kind, start='', end='', provider='', place='', phone='')
    if kind != 'closed':
        start, end = raw['start'], raw['end']
        if (type(start) is not str or type(end) is not str or not _TIME.fullmatch(start)
                or not _TIME.fullmatch(end) or start >= end):
            raise ValueError(f'Termín {number}: uveďte začátek a pozdější konec.')
        result.update(
            start=start, end=end,
            provider=_line(raw['provider'], f'Termín {number} · jméno ordinujícího', 90, required=kind == 'cover'),
            place=_line(raw['place'], f'Termín {number} · ordinace nebo adresa', 130, required=kind == 'cover'),
            phone=_phone(raw['phone']),
        )
    elif any(raw[k] != '' for k in ('start', 'end', 'provider', 'place', 'phone')):
        raise ValueError(f'Termín {number}: u zavřené ordinace neuvádějte hodiny ani kontakt.')
    return result


def _draft(value, identifier):
    if type(value) is not dict or set(value) != {'title', 'intro', 'terms', 'confirmed', 'entries'}:
        raise ValueError('Zkontrolujte vyplněné údaje.')
    if type(value['confirmed']) is not bool:
        raise ValueError('Neplatný stav potvrzení.')
    rows = value['entries']
    if type(rows) is not list or not 1 <= len(rows) <= MAX_ENTRIES:
        raise ValueError(f'Přidejte 1 až {MAX_ENTRIES} termínů.')
    entries = [_entry(row, i) for i, row in enumerate(rows, 1)]
    seen = set()
    for entry in entries:
        key = tuple(entry.values())
        if key in seen:
            raise ValueError('V rozpisu je stejný termín dvakrát.')
        seen.add(key)
    entries.sort(key=lambda e: (e['date'], e['service'], e['start'], e['provider']))
    keys = {(e['date'], e['service']) for e in entries if e['kind'] == 'closed'}
    if any((e['date'], e['service']) in keys for e in entries if e['kind'] == 'limited'):
        raise ValueError('Stejná služba nemůže mít celodenní volno a současně vlastní ordinační dobu.')
    return dict(id=identifier, title=_line(value['title'], 'Název oznámení', 100, required=True),
                intro=_line(value['intro'], 'Úvodní sdělení', 320),
                terms=_line(value['terms'], 'Podmínky ošetření a zástupu', 400),
                confirmed=value['confirmed'], entries=entries)


def change(store, owner, revision, action):
    if type(action) is not dict or set(action) not in ({'id', 'draft'}, {'remove'}):
        raise ValueError('Neplatný požadavek.')
    key = action.get('remove', action.get('id'))
    if type(key) is not str or (not _ID.fullmatch(key) and (key or 'remove' in action)):
        raise ValueError('Neplatný rozpis.')
    with closing(sqlite3.connect(store.path, timeout=10)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        obj = _load(db, owner)
        if type(revision) is not int or obj['revision'] != revision:
            raise Conflict('Rozpis byl mezitím změněn. Obnovte stránku a zkontrolujte poslední verzi.')
        drafts = obj['drafts']
        old = next((i for i, draft in enumerate(drafts) if draft['id'] == key), None)
        if key and old is None:
            raise ValueError('Tento rozpis už není k dispozici.')
        if 'remove' in action:
            drafts.pop(old)
        else:
            if old is None and len(drafts) >= MAX_DRAFTS:
                raise ValueError(f'Ukliďte staré rozpisy. Limit je {MAX_DRAFTS}.')
            draft = _draft(action['draft'], key or secrets.token_hex(12))
            key = draft['id']
            if old is None:
                drafts.insert(0, draft)
            else:
                drafts[old] = draft
        obj['revision'] += 1
        db.execute('REPLACE INTO state (owner,kind,value) VALUES(?,?,?)',
                   (owner, KEY, json.dumps(obj, ensure_ascii=False, separators=(',', ':'))))
        return dict(**obj, selected='' if 'remove' in action else key)


def for_day(store, owner, day):
    """Confirmed operational subset, with no public contact, intro or conditions."""
    if type(day) is not str or not _DATE.fullmatch(day):
        return []
    keys = ('date', 'service', 'kind', 'start', 'end', 'provider')
    seen = set()
    result = []
    for draft in read(store, owner)['drafts']:
        if not draft['confirmed']:
            continue
        for entry in draft['entries']:
            row = tuple(entry[k] for k in keys)
            if entry['date'] == day and row not in seen:
                seen.add(row)
                result.append({k: entry[k] for k in keys})
    return sorted(result, key=lambda e: (e['service'], e['start'], e['provider']))


def _date_label(raw):
    day = date.fromisoformat(raw)
    return f'{day.day}. {day.month}. {day.year}'


def _parts(entry):
    summary = f"{_date_label(entry['date'])} | {SERVICES[entry['service']]}: {KINDS[entry['kind']]}"
    time = f"{entry['start']}–{entry['end']}" if entry['start'] else ''
    body = ' · '.join(v for v in (time, entry['provider'], entry['place'],
                                  'tel. ' + entry['phone'] if entry['phone'] else '') if v)
    return summary, body


def exports(draft):
    lines = [_parts(entry) for entry in draft['entries']]
    intro, terms, title = (draft[k] for k in ('intro', 'terms', 'title'))
    joined = [f'{head} · {body}' if body else head for head, body in lines]
    text = '\n\n'.join(filter(None, (title, intro, '\n'.join(joined), terms)))
    fb = '\n\n'.join(filter(None, (title, intro, '\n'.join('• ' + line for line in joined), terms)))
    html = (f'<h2>{escape(title)}</h2>\n' + (f'<p>{escape(intro)}</p>\n' if intro else '')
            + '<ul>\n' + ''.join(f'  <li><strong>{escape(h)}</strong>'
                                 + (f' · {escape(b)}' if b else '') + '</li>\n' for h, b in lines)
            + '</ul>' + (f'\n<p>{escape(terms)}</p>' if terms else ''))
    return {'web': text, 'webHtml': html, 'facebook': fb}


def print_page(draft):
    """A monochrome A4 print page; entries may flow onto further sheets."""
    title = escape(draft['title'])
    rows = []
    for entry in draft['entries']:
        _, body = _parts(entry)
        rows.append(f"<li><span class=\"date\">{escape(_date_label(entry['date']))}</span>"
                    f"<div><strong>{escape(SERVICES[entry['service']])} · {escape(KINDS[entry['kind']])}</strong>"
                    + (f'<p>{escape(body)}</p>' if body else '') + '</div></li>')
    intro = f"<p>{escape(draft['intro'])}</p>" if draft['intro'] else ''
    terms = f"<p class=\"terms\">{escape(draft['terms'])}</p>" if draft['terms'] else ''
    return f'''<!doctype html><html lang="cs"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<style>
@page{{size:A4 portrait;margin:13mm}}
*{{box-sizing:border-box}} body{{margin:0;color:#171717;background:#fff;font:11pt/1.45 system-ui,sans-serif}}
main{{margin:28px auto;padding:0 20px;max-width:185mm}} h1{{font-size:23pt;line-height:1.15;overflow-wrap:anywhere;margin:8pt 0}}
.kicker{{font-size:9pt;font-weight:bold;text-transform:uppercase;letter-spacing:.1em}}
ul{{list-style:none;padding:0;margin:13pt 0;border-top:1.25pt solid}} li{{padding:7pt 0;border-bottom:.65pt solid #333;display:grid;grid-template-columns:31mm 1fr;gap:4mm;break-inside:avoid}}
.date{{font-weight:bold}} p{{margin:3pt 0 0;overflow-wrap:anywhere}} .terms{{border:1pt solid;padding:7pt 9pt;margin-top:12pt;break-inside:avoid}}
nav{{margin:0 0 16px;display:flex;flex-wrap:wrap;gap:12px;align-items:center}}
button{{padding:.5em 1em;color:#222;background:#fff;border:1px solid;cursor:pointer}}
@media print{{main{{max-width:none;margin:0;padding:0}}nav{{display:none}}}}
@media screen and (max-width:440px){{li{{grid-template-columns:1fr;gap:1px}}}}
</style></head><body><main>
<nav><a href="/#zastupy">Zpět na rozpisy</a><button type="button" id="print">Tisk / uložit do PDF</button></nav>
<div class="kicker">Stomatologie Ambrožovi · Provozní oznámení</div>
<h1>{title}</h1>{intro}<ul>{''.join(rows)}</ul>{terms}
</main><script>document.getElementById('print').addEventListener('click',()=>window.print())</script></body></html>'''
