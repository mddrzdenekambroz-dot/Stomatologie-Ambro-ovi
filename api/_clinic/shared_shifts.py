"""Public operating hours and restricted schedule selection for the employee portal."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def today() -> date:
    """Prague date even on Windows machines without an installed tzdata package."""
    now = datetime.now(timezone.utc)
    try:
        return now.astimezone(ZoneInfo('Europe/Prague')).date()
    except ZoneInfoNotFoundError:
        # Current European DST transitions, at 01:00 UTC on the last Sunday.
        def switch(month):
            last = datetime(now.year, month, 31, 1, tzinfo=timezone.utc)
            return last - timedelta(days=(last.weekday() + 1) % 7)
        offset = 2 if switch(3) <= now < switch(10) else 1
        return (now + timedelta(hours=offset)).date()


@lru_cache(maxsize=32)
def holidays(year: int) -> dict[date, str]:
    """Czech public holidays, including Good Friday and Easter Monday."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    easter = date(year, month, day + 1)
    return {
        date(year, 1, 1): 'Nový rok',
        easter - timedelta(days=2): 'Velký pátek',
        easter + timedelta(days=1): 'Velikonoční pondělí',
        date(year, 5, 1): 'Svátek práce',
        date(year, 5, 8): 'Den vítězství',
        date(year, 7, 5): 'Cyril a Metoděj',
        date(year, 7, 6): 'Den upálení mistra Jana Husa',
        date(year, 9, 28): 'Den české státnosti',
        date(year, 10, 28): 'Vznik samostatného československého státu',
        date(year, 11, 17): 'Den boje za svobodu a demokracii',
        date(year, 12, 24): 'Štědrý den',
        date(year, 12, 25): '1. svátek vánoční',
        date(year, 12, 26): '2. svátek vánoční',
    }


# Minutes after midnight. test_shared_shifts.py checks these values against the
# original JS planner, including lunch clipping and the assistant assignments.
_DENTAL = [[450, 930], [450, 930], [450, 930], [780, 1140], [450, 840]]
_ORTHO = [None, [780, 990], [540, 720], [780, 990], [540, 720]]
_HYGIENE = [[480, 840], [480, 720], [780, 1080], [450, 720], [780, 1080]]
_AM = [[420, 720], [420, 720], [420, 720], [420, 720], [420, 630]]
_PM = [[780, 1080], [780, 1080], [780, 1080], [780, 1110], [780, 960]]
_PRESETS = {
    'lean': dict(S1=_DENTAL, H1=_AM, H2=_PM,
                 S2=[[600, 1140], [600, 1140], [780, 1140], [420, 930], [780, 960]],
                 O=[None, [930, 1140], [540, 720], [930, 1140], [540, 720]]),
    'base': dict(S1=_DENTAL, S2=_DENTAL, O=_ORTHO, H1=_HYGIENE, H2=_HYGIENE),
    'late': dict(S1=_DENTAL, H1=_AM, H2=_PM, O=_ORTHO,
                 S2=[[780, 1140], [780, 1140], [780, 1140], [420, 930], [480, 960]]),
    'plus': dict(S1=_DENTAL, O=[[480, 720], *_ORTHO[1:]],
                 S2=[[660, 1140], [660, 1140], [660, 1140], [420, 900], [480, 960]],
                 H1=[[420, 870], [420, 870], [420, 870], [420, 870], [420, 840]],
                 H2=[[660, 1140], [660, 1140], [660, 1140], [660, 1140], [480, 720]])
}
_ASSISTANTS = {
    'A': [[['S1', 450, 720], ['S1', 780, 930]], [['S1', 450, 720], ['O1', 930, 1140]],
          [['S1', 450, 720], ['S1', 780, 930]], [['S2', 420, 690], ['O1', 930, 1140]],
          [['S1', 450, 720], ['S1', 780, 840]]],
    'B': [[['S2', 600, 720], ['S2', 780, 1140]], [['S2', 600, 720], ['S2', 780, 1140]],
          [['O1', 540, 720], ['S2', 780, 930]], [['S2', 690, 720], ['S1', 780, 1140]],
          [['O1', 540, 720], ['S2', 780, 960]]],
    'C': [[], [['S1', 780, 930], ['O2', 930, 1140]], [['O2', 540, 720], ['S2', 930, 1140]],
          [['S2', 780, 930], ['O2', 930, 1140]], [['O2', 540, 720]]],
}
_NAMES = {'lean': 'Tři asistentky', 'base': 'Souběžně', 'late': 'Posunuté směny',
          'plus': 'Rozšířené směny', 'own': 'Vlastní rozvrh'}
_ROLES = {'S1': 'Stomatologie 1', 'S2': 'Stomatologie 2', 'O': 'Ortodoncie 1 a 2',
          'H1': 'Hygiena 1', 'H2': 'Hygiena 2'}
_CURRENT = {'S1': 'Stomatologie', 'O': 'Ortodoncie', 'H1': 'Dentální hygiena'}


def _valid_custom(plan):
    def valid_span(item):
        if item is None:
            return True
        if type(item) is not list or len(item) != 2 or any(type(n) is not int or n % 15 for n in item):
            return False
        a, b = item
        return 420 <= a < b <= 1140 and not (720 <= a < 780 or 720 < b <= 780)

    return (type(plan) is dict and plan.keys() == _ROLES.keys()
            and all(type(week) is list and len(week) == 5 and all(map(valid_span, week))
                    for week in plan.values()))


def _plans(db):
    plans = _PRESETS.copy()
    if _valid_custom(db.get('ownShift')):
        plans['own'] = db['ownShift']
    return plans


def _split(span):
    if not span:
        return []
    a, b = span
    return [[start, end] for start, end in ((a, min(b, 720)), (max(a, 780), b)) if start < end]


def _union(spans):
    result = []
    for a, b in sorted(spans):
        if result and result[-1][1] >= a:
            result[-1][1] = max(result[-1][1], b)
        else:
            result.append([a, b])
    return result


def _row(label, days):
    minutes = sum(span[-1] - span[-2] for day in days for span in day)
    return dict(label=label, days=days, minutes=minutes)


def _project(key, plan):
    clinical = {r: [_split(span) for span in plan[r]] for r in _ROLES}
    rows = [_row(_ROLES[r], week) for r, week in clinical.items()]
    opening = [_union(span for week in clinical.values() for span in week[i]) for i in range(5)]
    # A fourth assistant is needed only while both dentists and the orthodontist work.
    gap = sum(max(0, min(b, d, f) - max(a, c, e)) for i in range(5)
              for a, b in clinical['S1'][i] for c, d in clinical['S2'][i] for e, f in clinical['O'][i])
    care = sum(row['minutes'] for row in rows)
    opened = sum(b-a for day in opening for a, b in day)
    rows += [_row('Recepce ráno', [[s for s in day if s[0] < 720] for day in opening]),
             _row('Recepce odpoledne', [[s for s in day if s[0] >= 780] for day in opening])]
    if key == 'lean':
        for role, week in _ASSISTANTS.items():
            rows.append(_row('Asistence ' + role, [[span.copy() for span in day] for day in week]))
    return dict(id=key, name=_NAMES[key], open=opened, care=care, gap=gap, rows=rows)


def _agenda(six, plan):
    start = today()
    if six:
        start = max(start, date(2028, 6, 1))
    else:
        plan = _PRESETS['base']
    columns = _ROLES if six else _CURRENT
    days = []
    for index in range(14):
        day = start + timedelta(days=index)
        i = day.weekday()
        if i >= 5:
            continue
        closed = holidays(day.year).get(day, '')
        days.append(dict(date=day.isoformat(), weekday=i, holiday=closed,
                         slots=[[] if closed else _split(plan[role][i]) for role in columns]))
    return dict(mode=6 if six else 2, start=start.isoformat(), end=(start + timedelta(days=13)).isoformat(),
                columns=list(columns.values()), days=days)


def read(db, mod, edit):
    """Only roles and intervals. No manager objects, patient visits or staff details."""
    if type(db) is not dict:
        raise ValueError('Správce zatím nesdílel podklady pro tento přehled.')
    plans = _plans(db)
    selected = db.get('shiftChoice')
    if type(selected) is not str or selected not in plans:
        selected = 'lean'
    if mod == 'agenda':
        return _agenda(db.get('mode') == 6, plans[selected])
    if mod == 'shifts':
        keys = plans.keys() if edit is True else [selected]
        return dict(choice=selected, plans=[_project(key, plans[key]) for key in keys])
    raise ValueError('Tento přehled není dostupný.')


def change(db, mod, action):
    """Caller handles authorization and the transaction's revision check."""
    if type(db) is not dict or mod != 'shifts':
        raise ValueError('Volba rozvrhu je dostupná jen v přehledu směn.')
    if (type(action) is not dict or set(action) != {'choice'}
            or type(action['choice']) is not str or action['choice'] not in _plans(db)):
        raise ValueError('Zvolte jednu z dostupných variant směn.')
    db['shiftChoice'] = action['choice']
