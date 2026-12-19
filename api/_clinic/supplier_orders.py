"""Supplier order journal. Validated input only; no supplier calls."""
from collections import Counter
from datetime import datetime, timezone
import re
import secrets

KEY = 'supplierOrders'
MAX_QTY = 999999
MAX_ORDERS = 1000
MAX_EVENTS = 300
REF = re.compile(r'[\w ./#:-]{1,64}', re.UNICODE)


def orders(model):
    return model.get(KEY, []) if model else []


def open_units(model):
    total = Counter()
    for order in orders(model):
        if order['status'] != 'open':
            continue
        for line in order['lines']:
            total[line['item']] += (line['packages'] - line['received']) * line['units']
    return total


def ensure_preserved(old, new):
    # General dashboard writes cannot fabricate or replace server-side history.
    if orders(old) != orders(new):
        raise ValueError('Objednávky se upravují pouze v evidenci dodavatelských objednávek.')
    if KEY in new and type(new[KEY]) is not list:
        raise ValueError('Neplatná evidence objednávek.')
    pending = open_units(old)
    if pending:
        before, after = _cards(old), _cards(new)
        for key in pending:
            if key not in after or (after[key].get('unit'), after[key].get('ean')) != (
                    before[key].get('unit'), before[key].get('ean')):
                raise ValueError('U nedodané objednávky nelze odstranit kartu ani změnit EAN či skladovou jednotku.')
            old_qty,new_qty=before[key].get('qty'),after[key].get('qty')
            if (type(new_qty) is not int or type(old_qty) is not int
                    or new_qty < 0 or new_qty > old_qty):
                raise ValueError('Dodávku potvrďte v dodavatelských objednávkách.')
            if after[key].get('order'):
                raise ValueError('Položka již čeká v dodavatelské objednávce.')


def _cards(model):
    raw = model.get('ops', {}).get('stock', [])
    rows = [r for r in raw if type(r) is dict and type(r.get('id')) is str]
    counts = Counter(r['id'] for r in rows)
    return {r['id']: r for r in rows if counts[r['id']] == 1}


def _reference(v):
    if type(v) is not str or not REF.fullmatch(v.strip()):
        raise ValueError('Zadejte číslo dokladu (max. 64 znaků).')
    return v.strip()


def _positive(v):
    return type(v) is int and 0 < v <= MAX_QTY


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def normalize(payload, shops):
    """Return canonical data for validation and idempotent matching after uncertain saves."""
    if type(payload) is not dict:
        raise ValueError('Neplatný požadavek.')
    op = payload.get('action')
    if op == 'record' and set(payload) == {'action', 'shop', 'reference', 'lines'}:
        shop = payload['shop']
        if type(shop) is not str or shop not in shops:
            raise ValueError('Vyberte dodavatele.')
        raw = payload['lines']
        if type(raw) is not list or not 1 <= len(raw) <= 200:
            raise ValueError('Vyberte zboží z košíku.')
        lines = []
        for line in raw:
            if (type(line) is not dict or set(line) != {'ean', 'packages', 'units'}
                    or type(line['ean']) is not str or not re.fullmatch(r'[0-9]{8}|[0-9]{13}', line['ean'])
                    or not _positive(line['packages']) or not _positive(line['units'])
                    or line['packages'] * line['units'] > MAX_QTY):
                raise ValueError('U každé položky zadejte kladný celý počet balení a jednotek v balení.')
            lines.append({k: line[k] for k in ('ean', 'packages', 'units')})
        if len({l['ean'] for l in lines}) != len(lines):
            raise ValueError('EAN lze v objednávce evidovat jen jednou.')
        return dict(action=op, shop=shop, reference=_reference(payload['reference']),
                    lines=sorted(lines, key=lambda x:x['ean']))
    if op in ('receive', 'close'):
        fields = {'action', 'order', 'reference'} | ({'lines'} if op == 'receive' else set())
        if set(payload) != fields or type(payload['order']) is not str or not re.fullmatch(r'[a-f0-9]{32}', payload['order']):
            raise ValueError('Zkontrolujte výběr objednávky.')
        result = dict(action=op, order=payload['order'], reference=_reference(payload['reference']))
        if op == 'receive':
            lines = payload['lines']
            if (type(lines) is not dict or not 1 <= len(lines) <= 200
                    or any(not re.fullmatch(r'[0-9]{8}|[0-9]{13}', key) or not _positive(n)
                           for key, n in lines.items())):
                raise ValueError('Zadejte kladný celý počet doručených balení.')
            result['lines'] = lines
        return result
    raise ValueError('Neznámá změna objednávky.')


def _find(model, key):
    return next((o for o in orders(model) if o['id'] == key), None)


def already_applied(model, action):
    if action['action'] == 'record':
        for order in orders(model):
            if order['shop'] == action['shop'] and order['reference'].casefold() == action['reference'].casefold():
                if [{k: l[k] for k in ('ean', 'packages', 'units')} for l in order['lines']] != action['lines']:
                    raise ValueError('Toto číslo objednávky je již evidováno s jiným obsahem.')
                return True
        return False
    order = _find(model, action['order'])
    if order is None:
        raise ValueError('Objednávka už není k dispozici.')
    for e in order['events']:
        if e['action'] == action['action'] and e['reference'].casefold() == action['reference'].casefold():
            if e.get('lines') != action.get('lines'):
                raise ValueError('Tento doklad již byl zaevidován s jiným množstvím.')
            return True
    return False


def apply(model, action, actor):
    """The caller has checked replay and revision and owns the write transaction."""
    op = action['action']
    cards = _cards(model)
    if op == 'record':
        if len(orders(model)) >= MAX_ORDERS:
            raise ValueError('Evidence dosáhla limitu objednávek. Požádejte o archivaci.')
        matching = {r['ean']: r for r in model.get('purchaseCart', []) if r['shop'] == action['shop']}
        pending = open_units(model)
        lines = []
        for data in action['lines']:
            code = data['ean']
            same = [c for c in cards.values() if c.get('ean') == code]
            if len(same) != 1 or code not in matching:
                raise ValueError('Vybrané zboží musí být v košíku i na jediné skladové kartě s příslušným EAN.')
            product = same[0]
            if data['packages'] != matching[code]['qty']:
                raise ValueError('Počet balení se změnil. Nejprve uložte správné množství v košíku.')
            if pending[product['id']] or product.get('order'):
                raise ValueError('Jedna z položek už čeká na dodání. Zkontrolujte evidované objednávky.')
            unit = product.get('unit')
            if type(unit) is not str or not unit.strip() or len(unit) > 24 or not unit.isprintable():
                raise ValueError('U skladové karty vyplňte skladovou jednotku.')
            lines.append(dict(**data, item=product['id'], name=product.get('name') or 'Materiál',
                              unit=unit, received=0))
        order = dict(id=secrets.token_hex(16), shop=action['shop'], reference=action['reference'],
                     at=_now(), actor=actor, status='open', lines=lines, events=[])
        model.setdefault(KEY, []).append(order)
        moved = {l['ean'] for l in lines}
        model['purchaseCart'] = [r for r in model['purchaseCart']
                                 if r['shop'] != action['shop'] or r['ean'] not in moved]
        return

    order = _find(model, action['order'])
    if order['status'] != 'open':
        raise ValueError('Tato objednávka už je uzavřená.')
    if len(order['events']) >= MAX_EVENTS and op == 'receive':
        raise ValueError('Objednávka dosáhla limitu dokladů. Požádejte o archivaci.')
    event = dict(action=op, reference=action['reference'], at=_now(), actor=actor)
    if op == 'close':
        order['events'].append(event)
        order['status'] = 'closed'
        return
    by_ean = {l['ean']: l for l in order['lines']}
    changes = []
    for ean, packs in action['lines'].items():
        line = by_ean.get(ean)
        if not line or packs > line['packages'] - line['received']:
            raise ValueError('Nelze přijmout více balení, než v objednávce zbývá.')
        row = cards.get(line['item'])
        if row is None or row.get('unit') != line['unit'] or row.get('ean') != ean:
            raise ValueError('Skladová karta se změnila. Obnovte přehled a zkontrolujte přiřazení.')
        qty = row.get('qty')
        inc = packs * line['units']
        if type(qty) is not int or qty < 0 or qty + inc > MAX_QTY:
            raise ValueError('Příjem by překročil limit skladu nebo množství na kartě není platné.')
        changes.append((line, packs, row, qty + inc, inc))
    for line, packs, row, new, inc in changes:
        hist = row.get('movements', [])
        hist = hist[:19] if type(hist) is list else []
        hist.insert(0, dict(at=event['at'], actor=actor, delta=inc, qty=new,
                            order=order['id'], reference=event['reference']))
        row.update(qty=new, movements=hist)
        line['received'] += packs
    event['lines'] = action['lines']
    order['events'].append(event)
    if all(l['received'] == l['packages'] for l in order['lines']):
        order['status'] = 'received'
