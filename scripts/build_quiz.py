"""
HSK Quiz Builder - No external dependencies required.
Reads .xlsx using only Python's standard library.
"""
import zipfile
import xml.etree.ElementTree as ET
import re
import json
import os
import sys

# --- CONFIGURATION ---
EXCEL_PATH    = r"C:\chinesemulti\data\Comprehensive HSK Words Master Sheet.xlsx"
TEMPLATE_PATH = r"C:\chinesemulti\webfile_test\template.html"
OUTPUT_HTML   = r"C:\chinesemulti\webfile_test\HSK_Quiz.html"

M = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}

HANZI_RE = re.compile(r'[\u4e00-\u9fff]')


def col_to_idx(letters):
    """'A' -> 0, 'B' -> 1, 'AA' -> 26"""
    n = 0
    for ch in letters.upper():
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def read_xlsx(path):
    """Return [(sheet_name, rows), ...] where rows = list of lists of strings."""
    out = []
    with zipfile.ZipFile(path) as z:
        names = z.namelist()

        # --- shared strings table ---
        shared = []
        if 'xl/sharedStrings.xml' in names:
            root = ET.fromstring(z.read('xl/sharedStrings.xml'))
            for si in root.findall('m:si', NS):
                shared.append(''.join(t.text or '' for t in si.iter(M + 't')))

        # --- sheet names + relationship ids ---
        wb = ET.fromstring(z.read('xl/workbook.xml'))
        sheets = [(s.get('name'), s.get(R + 'id'))
                  for s in wb.findall('m:sheets/m:sheet', NS)]

        # --- map relationship id -> file path ---
        rels = ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))
        rid_map = {rel.get('Id'): rel.get('Target') for rel in rels}

        for name, rid in sheets:
            target = rid_map.get(rid, '')
            spath = target.lstrip('/') if target.startswith('/') else 'xl/' + target
            if spath not in names:
                continue

            ws = ET.fromstring(z.read(spath))
            rows = []
            for row in ws.findall('m:sheetData/m:row', NS):
                cells, hi = {}, -1
                for c in row.findall('m:c', NS):
                    m = re.match(r'([A-Za-z]+)', c.get('r', ''))
                    if not m:
                        continue
                    idx = col_to_idx(m.group(1))
                    ctype = c.get('t')
                    val = ''
                    if ctype == 's':
                        v = c.find('m:v', NS)
                        if v is not None and v.text is not None:
                            i = int(v.text)
                            if i < len(shared):
                                val = shared[i]
                    elif ctype == 'inlineStr':
                        el = c.find('m:is', NS)
                        if el is not None:
                            val = ''.join(t.text or '' for t in el.iter(M + 't'))
                    else:
                        v = c.find('m:v', NS)
                        if v is not None:
                            val = v.text or ''
                    cells[idx] = val
                    hi = max(hi, idx)
                rows.append([cells.get(i, '') for i in range(hi + 1)])
            out.append((name, rows))
    return out


def find_header(rows, needed, scan=25):
    """Locate a header row containing all `needed` names. Returns (idx, lowered)."""
    for i, row in enumerate(rows[:scan]):
        low = [str(c).strip().lower() for c in row]
        if all(n in low for n in needed):
            return i, low
    return None, None


def main():
    if not os.path.exists(EXCEL_PATH):
        sys.exit(f"ERROR: Excel file not found:\n  {EXCEL_PATH}")
    if not os.path.exists(TEMPLATE_PATH):
        sys.exit(f"ERROR: template.html not found:\n  {TEMPLATE_PATH}")

    print(f"Reading: {os.path.basename(EXCEL_PATH)}\n")
    sheets = read_xlsx(EXCEL_PATH)

    words = {i: [] for i in range(1, 10)}
    seen = set()
    report = []

    def add(level, hanzi, pinyin, english, wtype=''):
        hanzi, pinyin, english = hanzi.strip(), pinyin.strip(), english.strip()
        if not (1 <= level <= 9):
            return 0
        if not HANZI_RE.search(hanzi) or not pinyin or not english:
            return 0
        if hanzi.lower() in ('symbol', 'char'):
            return 0
        key = hanzi + '|' + pinyin
        if key in seen:
            return 0
        seen.add(key)
        words[level].append({
            'hanzi': hanzi, 'pinyin': pinyin,
            'english': english, 'type': wtype.strip()
        })
        return 1

    for name, rows in sheets:
        added = 0
        kind = 'skipped'

        # ---- FORMAT 1: master list with explicit hsk_level column ----
        hi, hdr = find_header(rows, ['char', 'pinyin', 'hsk_level'])
        if hi is not None:
            ci = hdr.index('char')
            pi = hdr.index('pinyin')
            li = hdr.index('hsk_level')
            ti = hdr.index('translation') if 'translation' in hdr else None
            for row in rows[hi + 1:]:
                if len(row) <= max(ci, pi, li):
                    continue
                try:
                    lvl = int(float(str(row[li]).strip()))
                except (ValueError, TypeError):
                    continue
                eng = row[ti] if ti is not None and len(row) > ti else ''
                added += add(lvl, row[ci], row[pi], eng)
            kind = 'master list (hsk_level column)'

        # ---- FORMAT 2: sheet named "HSK Level N ..." ----
        else:
            m = re.search(r'HSK\s*(?:Course\s*)?Level\s*(\d+)', name, re.I)
            if m:
                lvl = int(m.group(1))
                hi, hdr = find_header(rows, ['symbol'])
                if hi is not None:
                    si = hdr.index('symbol')
                    pi = next((hdr.index(x) for x in
                               ('mandarin pinyin', 'pinyin') if x in hdr), si + 1)
                    di = next((hdr.index(x) for x in
                               ('description', 'translation', 'english') if x in hdr), pi + 1)
                    ti = next((hdr.index(x) for x in
                               ('english word type', 'word type', 'type') if x in hdr), None)
                    start = hi + 1
                    kind = f'level sheet (HSK {lvl})'
                else:
                    si, pi, di, ti, start = 0, 1, 2, 3, 0
                    kind = f'level sheet (HSK {lvl}, no header)'

                for row in rows[start:]:
                    if len(row) <= max(si, pi, di):
                        continue
                    wt = row[ti] if ti is not None and len(row) > ti else ''
                    added += add(lvl, row[si], row[pi], row[di], wt)

        report.append((name, kind, added))

    # ---- REPORT ----
    print("=" * 68)
    print(f"{'SHEET':<38} {'TYPE':<22} {'ADDED':>6}")
    print("=" * 68)
    for name, kind, added in report:
        short = name if len(name) <= 37 else name[:34] + '...'
        print(f"{short:<38} {kind:<22} {added:>6}")
    print("=" * 68)

    print("\nWORDS PER LEVEL:")
    total = 0
    for i in range(1, 10):
        n = len(words[i])
        total += n
        flag = '  <-- EMPTY!' if n == 0 else ''
        print(f"  HSK {i}: {n:>6} words{flag}")
    print(f"  TOTAL: {total:>5} unique words\n")

    if total < 20:
        sys.exit("ERROR: Almost no words found. Send me the sheet report above "
                 "and I'll adjust the parser.")

    # ---- INJECT INTO TEMPLATE ----
    with open(TEMPLATE_PATH, 'r', encoding='utf-8') as f:
        html = f.read()

    payload = json.dumps(words, ensure_ascii=False, separators=(',', ':'))

    # Replace placeholder AND the empty {} fallback that follows it
    pattern = re.compile(r'/\*__EMBEDDED_DATA__\*/\s*\{\s*\}')
    if pattern.search(html):
        html = pattern.sub(lambda _: payload, html, count=1)
    elif '/*__EMBEDDED_DATA__*/' in html:
        html = html.replace('/*__EMBEDDED_DATA__*/', payload, 1)
    else:
        sys.exit("ERROR: Placeholder /*__EMBEDDED_DATA__*/ not found in template.html")

    with open(OUTPUT_HTML, 'w', encoding='utf-8') as f:
        f.write(html)

    size_kb = os.path.getsize(OUTPUT_HTML) / 1024
    print(f"SUCCESS! Created:\n  {OUTPUT_HTML}  ({size_kb:.0f} KB)")
    print("\nDouble-click HSK_Quiz.html - it now contains your entire database.")


if __name__ == '__main__':
    main()