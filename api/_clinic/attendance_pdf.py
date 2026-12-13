"""One-page Czech payroll attachment from the server-validated monthly table.

Only uses the Python standard library. The compressed TrueType subsets and RGB
logo in sheet_assets.json are the same assets as in the browser's print view.
"""
from base64 import b64decode
from functools import lru_cache
import json
from pathlib import Path
from unicodedata import normalize
from zlib import compress

W, H = 595.28, 841.89
INK, GOLD, MUTED, RULE = '292825', '805c2b', '625f59', 'd9d3c8'
MONTHS = ('Leden', 'Únor', 'Březen', 'Duben', 'Květen', 'Červen',
          'Červenec', 'Srpen', 'Září', 'Říjen', 'Listopad', 'Prosinec')


@lru_cache(maxsize=1)
def _assets():
    data = json.loads(Path(__file__).with_name('sheet_assets.json').read_text(encoding='utf-8'))
    for face in data['faces']:
        face['glyphs'] = {chr(int(k)): v for k, v in face['gids'].items()}
        face['data'] = b64decode(face['data'], validate=True)
    return data['faces'], b64decode(data['logo'], validate=True)


def _rgb(color):
    return ' '.join(f'{v/255:.3f}' for v in bytes.fromhex(color))


def _hours(value):
    """The validated HH:MM totals are always a whole number of half hours."""
    if ':' not in value:
        return value
    hours, minutes = value.split(':')
    return f'{int(hours)},{int(minutes)*100//60:02d}'


class _Sheet:
    def __init__(self):
        self.faces, self.logo = _assets()
        self.used = [{}, {}]
        self.commands = []

    def rect(self, x, y, w, h, color):
        self.commands.append(f'{_rgb(color)} rg {x:.2f} {H-y-h:.2f} {w:.2f} {h:.2f} re f')

    def text(self, value, x, y, size, bold=False, color=INK, align='left', limit=527):
        # Encode user text only as hex glyph IDs. No received PDF or HTML is embedded.
        if not value:
            return
        i = int(bold)
        face = self.faces[i]
        glyphs = face['glyphs']
        ids = []
        for char in normalize('NFC', value):
            if char not in glyphs:
                char = '?'
            gid = glyphs[char]
            self.used[i][gid] = ord(char)
            ids.append(gid)
        scale = sum(face['widths'][gid] for gid in ids) / 1000
        if scale:
            size = min(size, limit / scale)
        if align == 'center':
            x -= scale * size / 2
        elif align == 'right':
            x -= scale * size
        encoded = ''.join(f'{gid:04x}' for gid in ids)
        self.commands.append(f'BT /F{i} {size:.2f} Tf {_rgb(color)} rg '
                             f'1 0 0 1 {x:.2f} {H-y:.2f} Tm <{encoded}> Tj ET')

    def wrap(self, value, limit=249, size=10.6):
        face = self.faces[1]
        glyphs = face['glyphs']
        lines, line, width = [], '', 0
        for char in normalize('NFC', value):
            advance = face['widths'][glyphs.get(char, glyphs['?'])] * size / 1000
            if width + advance > limit:
                split = line.rfind(' ')
                if split <= 0 or char == ' ':
                    split = len(line)
                lines.append(line[:split])
                line = line[split:].lstrip()
                width = sum(face['widths'][glyphs.get(c, glyphs['?'])] for c in line) * size / 1000
            if line or char != ' ':
                line += char
                width += advance
        return lines + [line]

    def compose(self):
        objects = [None] * 4  # reserve catalog, pages and page
        def add(value):
            objects.append(value.encode('ascii') if isinstance(value, str) else value)
            return len(objects) - 1

        def stream(data, properties=''):
            header = f'<< /Length {len(data)} /Filter /FlateDecode {properties} >>\nstream\n'
            return add(header.encode('ascii') + data + b'\nendstream')

        logo = stream(self.logo, '/Type /XObject /Subtype /Image /Width 219 /Height 72 '
                      '/BitsPerComponent 8 /ColorSpace /DeviceRGB')
        fonts = []
        for i, face in enumerate(self.faces):
            name = 'AMBRZB+NotoSans-Bold' if i else 'AMBRZR+NotoSans-Regular'
            l, b, r, t, asc, desc, cap = face['metrics']
            file = stream(face['data'], f"/Length1 {face['size']}")
            descriptor = add(f'<< /Type /FontDescriptor /FontName /{name} /Flags 32 '
                             f'/FontBBox [{l} {b} {r} {t}] /ItalicAngle 0 /Ascent {asc} '
                             f'/Descent {desc} /CapHeight {cap} /StemV {115 if i else 80} '
                             f'/FontFile2 {file} 0 R >>')
            ids = sorted(self.used[i])
            widths = ' '.join(f"{k} [{face['widths'][k]}]" for k in ids)
            sub = add(f'<< /Type /Font /Subtype /CIDFontType2 /BaseFont /{name} '
                      '/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> '
                      f'/FontDescriptor {descriptor} 0 R /CIDToGIDMap /Identity /W [{widths}] >>')
            cmap = ['/CIDInit /ProcSet findresource begin', '12 dict begin', 'begincmap',
                    '/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def',
                    '/CMapName /Adobe-Identity-UCS def', '/CMapType 2 def',
                    '1 begincodespacerange', '<0000> <FFFF>', 'endcodespacerange']
            for start in range(0, len(ids), 100):
                block = ids[start:start+100]
                cmap.append(f'{len(block)} beginbfchar')
                cmap.extend(f'<{gid:04X}> <{self.used[i][gid]:04X}>' for gid in block)
                cmap.append('endbfchar')
            cmap.extend(['endcmap', 'CMapName currentdict /CMap defineresource pop', 'end', 'end'])
            unicode_map = stream(compress('\n'.join(cmap).encode('ascii')))
            fonts.append(add(f'<< /Type /Font /Subtype /Type0 /BaseFont /{name} /Encoding /Identity-H '
                             f'/DescendantFonts [{sub} 0 R] /ToUnicode {unicode_map} 0 R >>'))
        content = stream(compress('\n'.join(self.commands).encode('ascii')))
        objects[1] = b'<< /Type /Catalog /Pages 2 0 R /Lang (cs-CZ) >>'
        objects[2] = b'<< /Type /Pages /Count 1 /Kids [3 0 R] >>'
        objects[3] = (f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {W} {H}] '
                      f'/Resources << /Font << /F0 {fonts[0]} 0 R /F1 {fonts[1]} 0 R >> '
                      f'/XObject << /Logo {logo} 0 R >> >> /Contents {content} 0 R >>').encode('ascii')
        output = bytearray(b'%PDF-1.7\n%\xe2\xe3\xcf\xd3\n')
        offsets = []
        for n, data in enumerate(objects[1:], 1):
            offsets.append(len(output))
            output.extend(f'{n} 0 obj\n'.encode('ascii') + data + b'\nendobj\n')
        start = len(output)
        output.extend(f'xref\n0 {len(objects)}\n0000000000 65535 f \n'.encode('ascii'))
        for offset in offsets:
            output.extend(f'{offset:010d} 00000 n \n'.encode('ascii'))
        output.extend((f'trailer\n<< /Size {len(objects)} /Root 1 0 R >>\n'
                       f'startxref\n{start}\n%%EOF\n').encode('ascii'))
        return bytes(output)


def _detail(row):
    if row[6] == 'Práce':
        text = row[21].removesuffix(' (svátek)')
        for k, title in ((12, 'pauza'), (19, 'přesčas')):
            if row[k] not in ('', '0:00'):
                text += ' · ' + title + ' ' + row[k]
        return text
    if row[6] == 'Svátek' and row[22]:
        return 'Svátek bez práce'
    return '' if row[6] == 'Bez zápisu' else row[6]


def render(payload, table):
    """Render a payload and its verified, header- and footer-inclusive table."""
    sheet = _Sheet()
    text, rect = sheet.text, sheet.rect
    year, month = payload['month'].split('-')
    name = payload['name']
    role = payload['body'].splitlines()[1].removeprefix(name).removeprefix(' · ')
    left, right, wide = 34, W-34, W-68
    logo_h = 124*72/219
    sheet.commands.append(f'q 124 0 0 {logo_h:.2f} {left} {H-25-logo_h:.2f} cm /Logo Do Q')
    text('Docházka zaměstnance', right, 43, 17, True, align='right')
    text(MONTHS[int(month)-1]+' '+year, right, 61, 11, True, GOLD, 'right')
    rect(left, 75, wide, 1.05, 'b08a54')
    names = (sheet.wrap(name), sheet.wrap(role))
    for k, title in enumerate(('Jméno a příjmení', 'Pracovní pozice')):
        x = left + 273*k
        text(title, x, 89, 8.1, color=MUTED)
        for j, line in enumerate(names[k]):
            text(line, x, 103+13*j, 10.6, True, limit=249)
    top = 117 + (max(map(len, names))-1)*13
    bottom, header = 620, 23
    columns = (left, left+96, left+163, right-104, right)
    days = table[1:-1]
    row_h = (bottom-top-header)/len(days)
    if row_h < 12:
        raise ValueError('Jméno nebo pracovní pozice jsou příliš dlouhé pro výkaz.')
    rect(left, top, wide, header, '443b31')
    for k, title in enumerate(('Den', 'Datum', 'Pracovní doba (od–do)', 'Započtené hodiny')):
        x = (columns[k]+columns[k+1])/2 if k else left+9
        text(title, x, top+15, 8.9, True, 'ffffff', 'center' if k else 'left')
    for i, row in enumerate(days):
        y = top + header + i*row_h
        base = y + row_h/2 + 3.1
        holiday, weekend = bool(row[5]), row[4] in ('Sobota', 'Neděle')
        if holiday or weekend:
            rect(left, y, wide, row_h, 'fcf2df' if holiday else 'f5f4f1')
        text(row[4]+(' · sv.' if holiday else ''), left+9, base, 9.1, holiday,
             GOLD if holiday else MUTED if weekend else INK, limit=81)
        text(row[3], (columns[1]+columns[2])/2, base, 9.1, align='center', limit=61)
        text(_detail(row), (columns[2]+columns[3])/2, base, 9.2, align='center',
             limit=columns[3]-columns[2]-10)
        text(row[22], (columns[3]+right)/2, base, 9.5, True, align='center', limit=90)
        rect(left, y+row_h-.42, wide, .42, RULE)
    for x in columns:
        rect(x-.24, top+header, .48, bottom-top-header, RULE)
    totals = table[-1]
    rect(left, bottom, wide, 24, 'f5ede1')
    text('Celkem započteno', columns[3]-14, bottom+15.7, 10, True, GOLD, 'right')
    text(totals[22]+' h', (columns[3]+right)/2, bottom+15.7, 11, True, GOLD, 'center', 99)
    planned = any(r[13] for r in days)
    groups = (('Odpracováno',15), ('Z toho oběd',23), ('Dovolená',25),
              ('Svátek bez práce',24), ('Náhradní volno',26), ('Jiné volno',27),
              ('Práce ve svátek',16), ('Práce o víkendu',17), ('Vykázaný přesčas',19),
              ('Nad plán',18), ('Plán',13), ('Další pauzy',12))
    part = (wide-34)/3
    for i, (label, col) in enumerate(groups):
        x, y = left+(i%3)*(part+17), 664+(i//3)*16
        value = '—' if col in (13,18) and not planned else _hours(totals[col])+' h'
        text(label, x, y, 8.55, color=MUTED, limit=part-48)
        text(value, x+part, y, 8.65, True, align='right', limit=47)
        rect(x, y+4.4, part, .48, RULE)
    text('Oběd 12:00–13:00 v rámci směny je zahrnut v odpracovaných hodinách.', left, 734, 8.1, color=MUTED)
    text('Práce o svátcích a víkendech i přesčas jsou již součástí odpracovaných hodin.', left, 745.4, 8.1, color=MUTED)
    for x, w, label in ((left,125,'Datum'), (right-205,205,'Podpis zaměstnance')):
        rect(x, 785, w, .6, '938977')
        text(label, x+w/2, 798, 8.4, color=MUTED, align='center')
    text('ID výkazu '+payload['reportId'], W/2, 820, 7, color='736e67', align='center')
    return sheet.compose()
