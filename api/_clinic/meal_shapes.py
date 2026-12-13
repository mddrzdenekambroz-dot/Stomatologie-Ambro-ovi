"""Small projections of the canteen's MCP responses. No network or account storage."""
from datetime import date
import json
import math
import re
import unicodedata


def _check(ok):
    if not ok:
        raise ValueError('Jídelna vrátila neúplná nebo neznámá data. Zkontrolujte objednávky přímo v jídelně.')


def _normalize(value, depth=0):
    _check(depth < 24)
    if isinstance(value, dict):
        return {re.sub(r'([a-z])([A-Z])', r'\1_\2', str(k)).lower(): _normalize(v, depth+1)
                for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize(v, depth+1) for v in value]
    return value


def _raw(value):
    for _ in range(8):
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except (ValueError, RecursionError):
                _check(False)
        elif isinstance(value, dict):
            _check(not (value.get('isError') or value.get('error') or value.get('status') in ('error','failed')))
            if 'structuredContent' in value:
                value = value['structuredContent']
            elif isinstance(value.get('content'), list):
                content = value['content']
                _check(content and isinstance(content[0], dict))
                value = content[0].get('text')
            elif 'jsonrpc' in value:
                value = value.get('result')
            else:
                break
        else:
            break
    _check(isinstance(value, (dict,list)))
    return _normalize(value)


def _get(row, *keys, default=None):
    return next((row[k] for k in keys if k in row), default)


def _flag(value):
    _check(value in (True,False,'true','false','1','0'))
    return value in (True,'true','1')


def _number(value, minimum=0):
    _check(type(value) in (str,int) and re.fullmatch(r'[0-9]{1,16}', str(value)) and int(value) >= minimum)
    return int(value)


def _text(value):
    if value is None:
        return ''
    _check(type(value) in (int,float,str) and (type(value) != float or math.isfinite(value)))
    return ' '.join(str(value).split())


def _name(value):
    _check(isinstance(value,str) and value.strip())
    return _text(value)


def _container(raw, *keys, instant=None):
    value = _raw(raw)
    for _ in range(8):
        if not isinstance(value,dict) or not any(k in value for k in (*keys,'data','result')):
            break
        _check(not value.get('error') and not value.get('is_error'))
        if instant is not None and 'instant_payments' in value:
            _check(_flag(value['instant_payments']) == instant)
        value = _get(value,*keys,'data','result')
        if value == {}:
            return []
    _check(isinstance(value,(dict,list)))
    return value


def canteens(raw):
    rows = _container(raw,'canteens','companies','menu_lists','items')
    if isinstance(rows,dict):
        _check(rows and all(k.isdigit() for k in rows))
        rows = list(rows.values())
    result = []
    for row in rows:
        _check(isinstance(row,dict))
        company = row.get('company',{})
        settings = row.get('settings',{})
        _check(isinstance(company,dict) and isinstance(settings,dict))
        entry = {**row, **company, **settings}
        result.append(dict(id=_number(_get(entry,'company_id','id'),1),
                           name=_name(_get(entry,'company_name','name','canteen_name')),
                           instant=_flag(entry.get('instant_payments',False))))
    _check(len({r['id'] for r in result}) == len(result))
    return result


def _count(row, key):
    if key+'_amount' in row:
        amount = _number(row[key+'_amount'])
        _check(amount or not row.get(key+'_portions'))
        return amount
    # An explicit empty list means no portions. Never infer zero from an absent field.
    groups = row.get(key+'_portions')
    _check(isinstance(groups,list))
    indices = set()
    for group in groups:
        _check(isinstance(group,dict) and isinstance(group.get('portion_indexes'),list) and group['portion_indexes'])
        for index in group['portion_indexes']:
            i = _number(index)
            _check(i not in indices)
            indices.add(i)
    return len(indices)


def _price(value):
    if isinstance(value,dict):
        amount = _text(_get(value,'formatted','amount','value'))
        _check(amount)
        return amount if 'formatted' in value else (amount + ' ' + _text(value.get('currency'))).strip()
    return _text(value)


def _allergens(value):
    if not isinstance(value,list):
        return _text(value)
    codes = [_text(_get(x,'code','number','allergen_code') if isinstance(x,dict) else x) for x in value]
    _check(all(codes))
    return ', '.join(codes)


def _lunch(code, category, name):
    text = unicodedata.normalize('NFD', category or name).encode('ascii','ignore').decode().lower()
    if code == '1' or re.search(r'\b(obed|hlavni|lunch|main course)',text):
        return True
    return code not in {'2','3','4','6','7','8','9','10','11'} and not re.search(
        r'\b(polevk|snidan|svacin|vecer|predkrm|salat|dezert|napoj|priloh|pecivo|soup|breakfast|snack|dinner|salad|dessert|drink)', text)


def _open(item, default=False):
    return _flag(item.get('can_order', default)) and not _flag(item.get('blocked',False))


def _foods(value, instant, parent_open, category=None):
    if isinstance(value, list):
        for item in value:
            _check(item != {})
            yield from _foods(item,instant,parent_open,category)
        return
    _check(isinstance(value,dict))
    if any(_flag(value[k]) for k in ('is_permanent_offer','is_permanent') if k in value) or (
            'food_id' in value and _flag(value.get('permanent_offer',False))):
        return
    if isinstance(value.get('food'),dict):
        value = {**value, **value['food']}
    if 'food_id' not in value and any(k in value for k in ('foods','items','categories','groups')):
        yield from _foods(_get(value,'foods','items','categories','groups'),instant,_open(value,True) and parent_open,value)
        return
    if 'food_id' not in value and 'id' not in value:
        for key, items in value.items():
            if key not in ('permanent_offer','permanent_offers','permanent_orders'):
                _check(isinstance(items,(list,dict)) and items)
                yield from _foods(items,instant,parent_open,category or ({} if key.isdigit() else {'type_name':key}))
        return
    row = {**{k:v for k,v in (category or {}).items() if k in ('type','type_name','food_type')}, **value}
    name = _name(_get(row,'name','food_name'))
    code = _text(_get(row,'type','food_type'))
    kind = _text(_get(row,'type_name','food_type_name'))
    count = _count(row,'ordered')
    if not instant and row.get('purchased_amount') is not None:
        _check(_number(row['purchased_amount']) == 0)
    paid = _count(row,'purchased') if instant else count
    yield dict(id=_number(_get(row,'food_id','id'),1), name=name, type=kind or code,
               price=_price(row.get('price')), allergens=_allergens(_get(row,'allergen_codes','allergens')),
               open=parent_open and _open(row), ordered=paid, basket=count if instant else 0,
               lunch=_lunch(code, kind or ('' if code.isdigit() else code),name))


def menu(raw, instant):
    _check(type(instant) is bool)
    rows = _container(raw,'days','menu','menus','items',instant=instant)
    if isinstance(rows,dict):
        entries = [(k,v) for k,v in rows.items() if re.fullmatch(r'\d{4}-\d\d-\d\d',k)]
        _check(entries)
    else:
        _check(all(isinstance(x,dict) for x in rows))
        entries = [(_get(x,'date','date_on','day'),x) for x in rows]
    result = []
    for day, row in entries:
        _check(isinstance(row,dict) and isinstance(day,str))
        try:
            _check(date.fromisoformat(day).isoformat() == day)
        except ValueError:
            _check(False)
        if 'instant_payments' in row:
            _check(_flag(row['instant_payments']) == instant)
        opened = _open(row)
        foods = _get(row,'foods','items','menu','categories','groups')
        _check(isinstance(foods,(list,dict)))
        items = list(_foods(foods,instant,opened))
        _check(len({f['id'] for f in items}) == len(items))
        deadline = row.get('deadline')
        if isinstance(deadline,dict):
            deadline = ' · '.join(label+' '+_text(deadline[k]) for k,label in
                                  [('soft','Běžná'),('hard','Konečná')] if deadline.get(k))
        result.append(dict(date=day, open=opened, deadline=_text(deadline), foods=items))
    _check(len({r['date'] for r in result}) == len(result))
    return sorted(result,key=lambda r:r['date'])


_LABELS = {
    'food_name':'Jídlo','type_name':'Druh jídla','date_on':'Datum','date':'Datum','deadline':'Uzávěrka',
    'amount':'Počet porcí','ordered_amount':'Objednáno','ordered':'Objednáno','purchased_amount':'Zaplaceno porcí',
    'basket_amount':'V košíku','quantity':'Počet porcí','portions':'Porce','price':'Cena',
    'unit_price':'Cena za porci','price_per_portion':'Cena za porci','total_price':'Cena celkem',
    'price_total':'Cena celkem','total':'Celkem','cost':'Cena','total_cost':'Cena celkem',
    'balance':'Zůstatek','credit':'Kredit','currency':'Měna','fee':'Poplatek','fees':'Poplatky',
    'order_fee':'Poplatek za objednávku','discount':'Sleva','refund':'Vrácená částka',
    'to_pay':'K úhradě','amount_due':'K úhradě','payment_required':'Nutná úhrada','instant_payments':'Platba přes košík',
    'balance_after_order':'Zůstatek po objednávce','order_total':'Cena celkem','order_price':'Cena objednávky',
    'food_price':'Cena jídla','price_per_unit':'Cena za porci','unit_cost':'Cena za porci','subtotal':'Mezisoučet',
    'supplement_name':'Příloha','packaging_name':'Obal','accessory_name':'Doplněk',
}
_TIMES = {'before':'Před změnou','previous':'Před změnou','old':'Před změnou','current':'Nyní',
          'after':'Po změně','resulting':'Po změně','new':'Po změně','projected':'Odhad','change':'Změna','delta':'Rozdíl'}


def preview(raw):
    """Only public order fields. Never render arbitrary keys, messages or account metadata."""
    rows = []

    def walk(obj, when='', context=''):
        if isinstance(obj,list):
            for item in obj:
                walk(item,when,context)
        if not isinstance(obj,dict):
            return
        for key,value in obj.items():
            if value is None:
                continue
            if key in _TIMES:
                walk({context:value} if context in _LABELS else value,_TIMES[key],context)
                continue
            if key in ('preview','state','result','data','order','orders','items','food','foods','item',
                       'basket','summary','changes','pricing','payment','details','effects','costs',
                       'resulting_order','new_order','order_preview','order_summary','totals'):
                if key == 'food' and isinstance(value,str):
                    rows.append(['Jídlo',_name(value)])
                else:
                    walk(value,when,key)
                continue
            label, period = _LABELS.get(key), when
            if key == 'name' and context in ('food','foods','item','items'):
                label = 'Jídlo'
            for word, title in _TIMES.items():
                field = key.removeprefix(word+'_').removesuffix('_'+word)
                if field != key and field in _LABELS:
                    label, period = _LABELS[field], title
                    break
            if not label:
                continue
            if isinstance(value,(list,dict)) and not (isinstance(value,dict) and any(
                    x in value for x in ('formatted','amount','value'))):
                walk(value,when,key)
                continue
            text = ('Ano' if value else 'Ne') if isinstance(value,bool) else _price(value)
            if text:
                rows.append([(period+' · ' if period else '')+label,text])

    walk(_raw(raw))
    _check(rows)
    return rows
