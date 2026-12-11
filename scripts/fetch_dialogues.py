"""Fetch textbook dialogues and write data/hsk_dialogues.js for webfile_test/HSK_dialogues.html.

Source (test run): Wikibooks "Chinese (Mandarin)", lessons 1-17, CC BY-SA.
Read through the official MediaWiki API, one page at a time with a pause between requests.
The raw pages are kept in data/dialogue_cache/ (not needed by the page) so a rerun does not
download them again; delete that folder to fetch fresh copies.

Each dialogue gets an HSK level from its words and grammar: the highest 2025 level of any of its HSK
words (data/hsk_word_list2025.tsv) and of any grammar point found in it (scripts/grammar_rules.py).
The text is split into words with jieba (pip install jieba); a piece jieba can't place on the list is
split again into listed words. Names and other proper nouns do not count either way.
Each dialogue keeps "top" (the words that set its level) and "g" (grammar found: [number, level, name]).

Usage:  python scripts/fetch_dialogues.py
        python scripts/fetch_dialogues.py --regrade   (re-level data/hsk_dialogues.js only, no downloads)
"""
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True                      # no __pycache__ folder in the repo
sys.path.insert(0, str(Path(__file__).resolve().parent))
import grammar_rules  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "dialogue_cache"
OUTPUT = ROOT / "data" / "hsk_dialogues.js"
WORD_LIST = ROOT / "data" / "hsk_word_list2025.tsv"
API = "https://en.wikibooks.org/w/api.php"
BOOK = "Chinese (Mandarin)"
LESSONS = range(1, 18)
USER_AGENT = "HSK-dialogue-builder/0.1 (personal study tool)"
COVERAGE = 1.0   # every HSK word must be at or below the dialogue's level (2025 syllabus, strictly)
LEVEL_OVERRIDES = {}   # "wb-5-1": 4 - set a dialogue's level by hand when the word count gets it wrong

sys.stdout.reconfigure(encoding="utf-8")
CJK = re.compile(r"[㐀-鿿]")


def fetch_wikitext(title):
    CACHE.mkdir(parents=True, exist_ok=True)
    cached = CACHE / (re.sub(r"[^\w]+", "_", title) + ".txt")
    if cached.exists():
        return cached.read_text(encoding="utf-8")
    query = urllib.parse.urlencode({"action": "parse", "page": title, "prop": "wikitext",
                                    "format": "json", "formatversion": 2})
    req = urllib.request.Request(API + "?" + query, headers={"User-Agent": USER_AGENT})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.load(r)
            break
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 3:
                raise
            wait = int(e.headers.get("Retry-After") or 30)
            print(f"  the API asked us to slow down; waiting {wait}s")
            time.sleep(wait)
    time.sleep(4)   # be gentle with the API
    if "error" in data:
        print("  skipped", title, "-", data["error"].get("info"))
        return ""
    text = data["parse"]["wikitext"]
    cached.write_text(text, encoding="utf-8")
    return text


# Characters that only appear in one script, to tell simplified and traditional columns apart.
SIMP_ONLY = set("们这么吗个说请问车时间电话国学东欧书门课饭还见难过颜现汉语热红绿乐爱样钟边对开谁医药觉头脸发烧为欢长银岛种处丽风产体总带简")
TRAD_ONLY = set("們這麼嗎個說請問車時間電話國學東歐書門課飯還見難過顏現漢語熱紅綠樂愛樣鐘邊對開誰醫藥覺頭臉發燒為歡長銀島種處麗風產體總帶簡")
TONE = re.compile(r"[āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ]")
SPEAKER = re.compile(r"^\s*([^:：。，？！,.?!（）()]{1,14}?)\s*[:：]\s*(.+)$")
LABEL = re.compile(r"^'''[^']+'''$")          # '''Simplified Chinese''' inside a cell starts a new column
END_HEADINGS = re.compile(r"^==+\s*(Vocabulary|Grammar|语法|Note|Notes|Explaination|Explanation|English|Exercise)", re.M | re.I)


def clean(s):
    s = re.sub(r"<ref[^>]*>.*?</ref>", "", s, flags=re.S)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    s = re.sub(r"\{\{[^{}]*\}\}", "", s)
    s = re.sub(r"'{2,}", "", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"【\d+】|\u200b", "", s)
    return re.sub(r"\s+", " ", s).strip()


def cell_text(cell):
    """Drop a cell's attribute prefix: 'align="left" valign="top" |text' -> 'text'."""
    m = re.match(r'^\s*(?:(?:align|valign|width|style|colspan|rowspan)\s*=\s*("[^"]*"|\S+)\s*)+\|(?!\|)', cell)
    return cell[m.end():] if m else cell


def lines_of(cell):
    """A cell's lines (split at <br> and newlines). A bold label line starts a new column."""
    cols, cur = [], []
    for part in re.split(r"<br\s*/?>|\n", cell, flags=re.I):
        if LABEL.match(part.strip()):
            if cur:
                cols.append(cur)
            cur = []
            continue
        t = clean(part)
        if t and t != "|":
            cur.append(t)
    if cur:
        cols.append(cur)
    return cols


def table_columns(table):
    """Columns of text lines from one wiki table.
    Block tables (a whole column of lines in one cell) give one column per cell.
    Row tables (one line per row, "speaker | text" pairs) give one column per pair position."""
    body = re.sub(r"^\{\|.*$|^\|\}.*$", "", table, flags=re.M)
    rows = []
    for chunk in re.split(r"^\|-.*$", body, flags=re.M):
        cells, header = [], False
        for line in chunk.split("\n"):
            if line.startswith("!"):
                header = True
                continue
            if line.startswith("|"):
                cells.extend(cell_text(c) for c in line[1:].split("||"))
            elif cells:
                cells[-1] += "\n" + line
        rows.append((header, cells))
    multi = any(sum(1 for c in cells for col in lines_of(c) for _ in col) > len([c for c in cells if c.strip()]) + 1
                for _, cells in rows)
    if multi:
        return [col for _, cells in rows for c in cells for col in lines_of(c)]
    # Row table: the n-th text cell of each row (speaker cells joined to their text) is column n;
    # a header row ("! Pinyin ! English") starts a new set of columns.
    cols, section = {}, 0
    for header, cells in rows:
        if header and not any(clean(c) for c in cells):
            section += 1
            continue
        texts = [clean(c) for c in cells]
        texts = [t for t in texts if t]
        k = 0
        i = 0
        while i < len(texts):
            t = texts[i]
            if re.search(r"[:：]$", t) and len(t) <= 15 and i + 1 < len(texts):
                t = t + " " + texts[i + 1]   # "金妮:" + "你好。"
                i += 1
            cols.setdefault((section, k), []).append(t)
            k += 1
            i += 1
    return list(cols.values())


def kind_of(col):
    text = " ".join(col)
    if CJK.search(text):
        simp = sum(ch in SIMP_ONLY for ch in text)
        trad = sum(ch in TRAD_ONLY for ch in text)
        return "trad" if trad > simp else "simp"
    words = re.findall(r"[A-Za-z']+", text.lower())
    english = sum(w in EN_COMMON for w in words)
    # Tone marks alone are not enough: English lines can have names like "Xiǎo Měi".
    return "en" if english >= max(2, len(words) * 0.12) or len(TONE.findall(text)) < 3 else "py"


EN_COMMON = set("the a an is are am was were be you i he she it we they my your his her this that what where how who "
                "to of in on at and or not no yes do does did have has with for from about very please thank thanks "
                "hello good see will can would should there here its it's i'm let's don't".split())


def split_speaker(line):
    m = SPEAKER.match(line)
    return (m.group(1).strip(), m.group(2).strip()) if m else ("", line)


def piece_columns(piece):
    tables = re.findall(r"^\{\|.*?^\|\}", piece, flags=re.M | re.S)
    if tables:
        return [c for t in tables for c in table_columns(t)]
    # No table (Lesson 12): each section heading starts a column, the lines under it are its text.
    cols = []
    for sec in re.split(r"^==.*==\s*$", piece, flags=re.M)[1:]:
        lines = [clean(l) for l in sec.split("\n")]
        lines = [l for l in lines if l]
        if lines:
            cols.append(lines)
    return cols


def build_piece(name, piece):
    cols = [c for c in piece_columns(piece) if c]
    by_kind = {}
    for c in cols:
        by_kind.setdefault(kind_of(c), []).append(c)
    zh = [l for c in by_kind.get("simp", []) for l in c]
    if len(zh) < 3:
        return None
    py = [l for c in by_kind.get("py", []) for l in c]
    en = [l for c in by_kind.get("en", []) for l in c]
    # Chinese lines only: a grammar note in English with one character in it is not a line of the text.
    zh = [l for l in zh if len(CJK.findall(l)) >= max(2, len(re.sub(r"\s", "", l)) * 0.4)]
    if len(zh) < 3 or sum(len(CJK.findall(l)) for l in zh) / len(zh) < 4:
        return None   # too short: a list of single characters, not a text
    if len(py) != len(zh):
        print(f"    {name}: {len(zh)} Chinese lines, {len(py)} pinyin lines - pinyin left out")
        py = []
    if len(en) != len(zh):
        if en:
            print(f"    {name}: {len(zh)} Chinese lines, {len(en)} English lines - English left out")
        en = []
    lines = []
    for i, z in enumerate(zh):
        sp, text = split_speaker(z)
        sp_py, text_py = split_speaker(py[i]) if py else ("", "")
        sp_en, text_en = split_speaker(en[i]) if en else ("", "")
        lines.append({"sp": sp, "zh": text, "py": text_py, "spEn": sp_en or sp_py, "en": text_en})
    talk = sum(1 for l in lines if l["sp"]) >= len(lines) / 2
    return {"name": name, "kind": "dialogue" if talk else "text", "lines": lines}


def parse_dialogues(text):
    """The dialogues and texts of a lesson page, before its Vocabulary/Grammar sections."""
    body = END_HEADINGS.split(text)[0]
    parts = re.split(r"^(?:===\s*((?:Dialogue|Text)[^=]*?)\s*===|'''((?:Dialogue|Text)[^']*)''')\s*$", body, flags=re.M)
    pieces = []
    if len(parts) > 1:
        for i in range(1, len(parts), 3):
            pieces.append(((parts[i] or parts[i + 1]).strip(), parts[i + 2]))
    else:
        pieces.append(("Text", body))
    out = []
    for name, piece in pieces:
        d = build_piece(name, piece)
        if d:
            out.append(d)
    # Lessons 7-9 put the English in a "Translation" section further down: in a table whose last
    # column is the natural translation (the column before it is word by word), or as plain lines.
    trans = translations(text)
    for d in (d for d in out if not any(l["en"] for l in d["lines"])):
        # the last one of the right length: the natural translation comes after the word-by-word one
        match = next((t for t in reversed(trans) if len(t) == len(d["lines"])), None)
        if match:
            trans = trans[trans.index(match) + 1:]   # the next piece's English comes after this one
            for line, en in zip(d["lines"], match):
                sp, line["en"] = split_speaker(en)
                line["spEn"] = sp or line["spEn"]
        else:
            print(f"    {d['name']}: no English translation with {len(d['lines'])} lines found")
    return out


def translations(text):
    m = re.search(r"^=+\s*Translation.*$", text, flags=re.M | re.I)
    if not m:
        return []
    sec = re.split(r"^==", text[m.end():], flags=re.M)[0]
    tables = re.findall(r"^\{\|.*?^\|\}", sec, flags=re.M | re.S)
    if not tables:
        lines = [clean(l) for l in sec.split("\n")]
        lines = [l for l in lines if l and not l.startswith("{{")]
        return [lines] if lines else []
    out = []
    for t in tables:
        body = re.sub(r"^\{\|.*$|^\|\}.*$|^\|-.*$", "", t, flags=re.M)
        for cell in re.split(r"\|\||^\|", body, flags=re.M):   # "||" first, or "||x" leaves "|x"
            out.extend(col for col in lines_of(cell) if kind_of(col) == "en")
    return out


def load_levels():
    """word -> lowest HSK level it appears at."""
    levels = {}
    rows = WORD_LIST.read_text(encoding="utf-8").splitlines()
    head = [h.strip().lower() for h in rows[0].lstrip("﻿").split("\t")]
    i_lv, i_word = head.index("level"), head.index("word")
    for row in rows[1:]:
        c = row.split("\t")
        m = re.match(r"\d+", c[i_lv].strip()) if len(c) > i_lv else None
        word = re.sub(r"\d+$", "", c[i_word].strip()) if len(c) > i_word else ""
        if m and word and CJK.search(word):
            lv = int(m.group())
            levels[word] = min(lv, levels.get(word, 99))
    return levels


def words_in(text, levels):
    """HSK words of the text, split by jieba. A proper noun (法国, 史密斯) is skipped. Any other piece
    not on the list is split again into listed words; a lone character above HSK 3 from such a split
    is usually part of a name or a rare word, so it is left out."""
    import jieba.posseg
    found = []
    for piece in jieba.posseg.lcut(text):
        w, flag = piece.word, piece.flag
        if w in levels:
            found.append(w)
        elif not flag.startswith(("nr", "ns", "nt", "nz")) and grammar_rules.CJK_RUN.search(w):
            found += [p for p in grammar_rules.resplit(w) if p in levels and (len(p) > 1 or levels[p] <= 3)]
    return found


def grade(dialogue, levels):
    """(level, words above that level, words that set the level, grammar points found)."""
    # Names are not vocabulary: 文 in 欧文 must not make a dialogue HSK 3.
    names = {l["sp"] for l in dialogue["lines"] if l["sp"]}
    names |= {n[i:i + 2] for n in names if len(n) >= 3 for i in range(len(n) - 1)}   # 王明 inside 小王明
    found, points = [], set()
    for line in dialogue["lines"]:
        text = re.sub(r"[()（）]", "", line["zh"])     # 认(识)不认识: the bracket marks a part you may drop
        for n in sorted(names, key=len, reverse=True):
            text = text.replace(n, "他")             # a stand-in keeps the sentence whole for the grammar
        found += words_in(text, levels)
        points.update(grammar_rules.detect(grammar_rules.Sent.from_text(text)))
    for lo in range(1, 8):                       # COVERAGE < 1 lets a few words sit above the level
        if sum(levels[w] <= lo for w in found) / max(len(found), 1) >= COVERAGE:
            break
    lv = max(lo, grammar_rules.grammar_level(points))
    hard = sorted({w for w in found if levels[w] > lv}, key=lambda w: levels[w])
    top = sorted({w for w in found if levels[w] == lv})
    grammar = [[no, grammar_rules.POINTS[no]["level"], grammar_rules.label(no)]
               for no in sorted(points, key=lambda n: (grammar_rules.POINTS[n]["level"], int(n)))]
    return lv, hard, top, grammar


# ---------------- MSU Elementary Chinese I and II (files saved in book/) ----------------
# Pressbooks exports (Export > XHTML) of https://openbooks.lib.msu.edu/chs101/ and /chs102/,
# by Wenying Zhou, CC BY-NC 4.0. Their site blocks scripted downloads, so the files are saved by hand.
BOOK_DIR = ROOT / "book"
MSU_BOOKS = [
    {"id": "msu1", "file": "Elementary-Chinese-I-*.html", "name": "Elementary Chinese I (Wenying Zhou, MSU)",
     "url": "https://openbooks.lib.msu.edu/chs101/"},
    {"id": "msu2", "file": "Elementary-Chinese-II-*.html", "name": "Elementary Chinese II (Wenying Zhou, MSU)",
     "url": "https://openbooks.lib.msu.edu/chs102/"},
]
TRANSLATIONS = ROOT / "data" / "dialogue_translations.json"   # English for books that have none: {"zh line": "English"}
LATIN = re.compile(r"[A-Za-z]")


def html_lines(fragment):
    fragment = re.sub(r"<br\s*/?>|</p>|</div>", "\n", fragment, flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", "", fragment)).replace("\u00a0", " ")
    return [re.sub(r"\s+", " ", l).strip() for l in text.split("\n") if l.strip()]


def msu_line(raw, trans, missing, names=()):
    """One book line -> {sp, zh, py, spEn, en}. English stage directions ("(Li Xiaopeng is a freshman ...)")
    become a note with only English."""
    sp, text = split_speaker(raw)
    if len(LATIN.findall(text)) > len(CJK.findall(text)):   # judge the words, not the speaker "Wang Gui"
        return {"sp": "", "zh": "", "py": "", "spEn": "", "en": raw}
    en = trans.get(text) or trans.get(raw) or ""
    if not en:
        missing.append(text)
    sp_latin = bool(LATIN.search(sp)) and not CJK.search(sp)
    return {"sp": sp, "zh": text, "py": to_pinyin(text, proper=names), "spEn": sp if sp_latin else name_pinyin(sp) if sp else "", "en": en}


def msu_dialogues(trans):
    out, missing = [], []
    for book in MSU_BOOKS:
        files = sorted(BOOK_DIR.glob(book["file"]))
        if not files:
            print(f"{book['name']}: no file matching book/{book['file']}, skipped")
            continue
        s = files[0].read_text(encoding="utf-8")
        s = s[s.index("</ul>"):]   # after the table of contents
        for ch in re.split(r'<div class="chapter[^"]*" id="chapter-', s)[1:]:
            m = re.search(r'<h1 class="chapter-title">(.*?)</h1>', ch, re.S)
            title = html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip() if m else ""
            tm = re.match(r"Lesson\s*(\d+)\s*:?\s*(Dialogue\s*\d+)\s*:?\s*(.*)$", title)
            if not tm:
                continue
            lesson, name, topic = int(tm.group(1)), tm.group(2), tm.group(3).strip()
            body = ch.split('class="ugc chapter-ugc">', 1)[1]
            link = re.search(r"https://openbooks\.lib\.msu\.edu/chs10\d/\?p=\d+", body)
            # "Dialogue:" / "Narration:" sections (an <h1> or <h2>) up to the audio boxes or the next heading
            raw_lines = []
            for sec in re.split(r"<h[12][^>]*>", body)[1:]:
                head, _, rest = sec.partition("</h")
                head = re.sub(r"<[^>]+>|&nbsp;", " ", head).strip().rstrip(":：").strip().lower()
                if not head.startswith(("dialogue", "narration")):
                    continue
                rest = rest.split(">", 1)[1] if ">" in rest else rest
                rest = re.split(r'<div class="textbox|<h[1-3][\s>]|<table', rest)[0]
                raw_lines += html_lines(rest)
            names = {split_speaker(l)[0] for l in raw_lines} - {""}
            names = {n for n in names if CJK.search(n) and not re.search(r"老师|们|员|大爷|叔叔|妈妈|爸爸|女儿|室友", n)}
            lines = [msu_line(l, trans, missing, names) for l in raw_lines]
            if not lines:
                print(f"  {book['id']} {title}: no dialogue found")
                continue
            talk = sum(1 for l in lines if l["sp"]) >= len([l for l in lines if l["zh"]]) / 2
            out.append({"src": book["id"], "id": f"{book['id']}-{lesson}-{name.split()[-1]}", "lesson": lesson,
                        "title": topic or title, "name": name, "kind": "dialogue" if talk else "text",
                        "lines": lines, "url": link.group(0) if link else book["url"]})
    if missing:
        print(f"\n{len(missing)} MSU lines have no English yet (add them to {TRANSLATIONS.name}):")
        for t in missing[:10]:
            print("   ", t)
        (CACHE / "msu_missing_english.txt").write_text("\n".join(missing), encoding="utf-8")
    return out


# ---------------- pinyin from the HSK word list ----------------
TONE_MARKS = {"a": "āáǎà", "e": "ēéěè", "i": "īíǐì", "o": "ōóǒò", "u": "ūúǔù", "ü": "ǖǘǚǜ"}
PUNCT = {"，": ", ", "。": ". ", "？": "? ", "！": "! ", "：": ": ", "；": "; ", "、": ", ", "（": " (", "）": ") ",
         "“": ' "', "”": '" ', "‘": " '", "’": "' ", "《": " «", "》": "» ", "…": "… ", "—": " – ", "～": "~"}
_PINYIN = None


def numbered_to_marks(syl):
    """'hao3' -> 'hǎo', 'lv4' -> 'lǜ', 'ma5' -> 'ma'."""
    m = re.match(r"^([a-zü:v]+)([1-5])$", syl.lower())
    if not m:
        return syl
    base, tone = m.group(1).replace("u:", "ü").replace("v", "ü"), int(m.group(2))
    if tone == 5:
        return base
    for v in ("a", "e"):            # a or e takes the mark
        if v in base:
            return base.replace(v, TONE_MARKS[v][tone - 1], 1)
    if "ou" in base:                # then the o of ou
        return base.replace("o", TONE_MARKS["o"][tone - 1], 1)
    for i in range(len(base) - 1, -1, -1):   # else the last vowel
        if base[i] in TONE_MARKS:
            return base[:i] + TONE_MARKS[base[i]][tone - 1] + base[i + 1:]
    return base


def pinyin_tables():
    """word -> [syllables] (first reading in the list) and char -> its most common syllable."""
    global _PINYIN
    if _PINYIN:
        return _PINYIN
    from collections import Counter
    rows = WORD_LIST.read_text(encoding="utf-8").splitlines()
    head = [h.strip().lower() for h in rows[0].lstrip("\ufeff").split("\t")]
    i_word, i_num = head.index("word"), head.index("pinyin_numbered")
    words, chars = {}, {}
    for row in rows[1:]:
        c = row.split("\t")
        word = re.sub(r"\d+$", "", c[i_word].strip())
        syls = c[i_num].split()
        if len(syls) != len(word) or not CJK.search(word):
            continue
        words.setdefault(word, syls)
        for ch, sy in zip(word, syls):
            chars.setdefault(ch, Counter())[sy] += 1 if len(word) > 1 else 5   # its own entry counts most
    _PINYIN = (words, {ch: cnt.most_common(1)[0][0] for ch, cnt in chars.items()}, max(map(len, words)))
    return _PINYIN


UNKNOWN_CHARS = {}
# Readings the HSK list cannot give: surnames (李 is only in 行李, as li5) and place names.
EXTRA_WORDS = {"李": "li3", "张": "zhang1", "王": "wang2", "刘": "liu2", "陈": "chen2", "杨": "yang2", "赵": "zhao4",
               "黄": "huang2", "周": "zhou1", "吴": "wu2", "谢": "xie4", "白": "bai2", "高": "gao1", "常": "chang2",
               "北京": "bei3 jing1", "上海": "shang4 hai3", "故宫": "gu4 gong1", "北海": "bei3 hai3", "天安门": "tian1 an1 men2",
               "北大": "bei3 da4", "中餐馆": "zhong1 can1 guan3"}
NUMERAL = set("第零一二三四五六七八九十百千万两几")
SUBJECT = set("我你他她它们咱也就还都")


PLACES = {"北京", "上海", "故宫", "北海", "天安门", "北大"}


def name_pinyin(name):
    """李文美 -> Lǐ Wénměi, 北京 -> Běijīng, 高先生 -> Gāo Xiānsheng."""
    syl = to_pinyin(name, plain=True).replace(" ", "")
    first = to_pinyin(name[0], plain=True) if len(name) > 1 and EXTRA_WORDS.get(name[0]) else ""
    if first and name not in PLACES:
        rest = to_pinyin(name[1:], plain=True).replace(" ", "")
        return first[:1].upper() + first[1:] + " " + rest[:1].upper() + rest[1:]
    return syl[:1].upper() + syl[1:]


def to_pinyin(text, names=False, proper=(), plain=False):
    """Pinyin for a line: words from the HSK list (so 还行, 起得 read right), else each character's
    most common reading, with the tone changes of 一 and 不 that textbooks mark."""
    words, chars, longest = pinyin_tables()
    # tokens: ("raw", text) or ("w", [numbered syllables], chinese)
    toks, i = [], 0
    proper = [] if plain else sorted(set(proper) | PLACES, key=len, reverse=True)
    while i < len(text):
        name = next((n for n in proper if len(n) > 1 and text.startswith(n, i)), None)
        if name:   # a speaker's name or a place, written with capitals
            toks.append(("raw", " " + name_pinyin(name) + " ", name))
            i += len(name)
            continue
        if not CJK.search(text[i]):
            j = i
            while j < len(text) and not CJK.search(text[j]):
                j += 1
            chunk = text[i:j]
            for k, v in PUNCT.items():
                chunk = chunk.replace(k, v)
            toks.append(("raw", chunk, ""))
            i = j
            continue
        for n in range(min(longest, len(text) - i), 1, -1):
            w = text[i:i + n]
            syl = EXTRA_WORDS.get(w, "").split() or words.get(w)
            # 好不好, 去不去: "X不" before X is a question, not the word 好不
            if syl and not (w.endswith("不") and text[i + n:i + n + 1] == w[-2]):
                toks.append(("w", list(syl), w))
                i += n
                break
        else:
            ch = text[i]
            if ch == "得" and i and text[i - 1] in SUBJECT and i + 1 < len(text) and CJK.search(text[i + 1]):
                sy = "dei3"                        # 我得去: "must"
            elif ch == "得":
                sy = "de5"
            else:
                sy = (EXTRA_WORDS.get(ch) or (words.get(ch) or [chars.get(ch)])[0])
            if sy is None:
                UNKNOWN_CHARS[ch] = UNKNOWN_CHARS.get(ch, 0) + 1
                toks.append(("raw", ch, ""))
            else:
                toks.append(("w", [sy.split("/")[0]], ch))   # 谁 shei2/shui2
            i += 1
    # 不 before a 4th tone -> bú; 一 before a 4th tone -> yí, before others -> yì (not in numbers: 第一, 十一, 一月)
    flat = [(t, k) for t, tok in enumerate(toks) if tok[0] == "w" for k in range(len(tok[1]))]
    for n, (t, k) in enumerate(flat):
        syl = toks[t][1][k]
        nxt = toks[flat[n + 1][0]][1][flat[n + 1][1]] if n + 1 < len(flat) and flat[n + 1][0] - t <= 1 else ""
        if not nxt or not nxt[-1].isdigit():
            continue
        if syl == "bu4" and nxt.endswith("4"):
            toks[t][1][k] = "bu2"
        elif syl == "yi1" and len(toks[t][1]) == 1:
            prev = text_before = toks[t - 1][2][-1:] if t and toks[t - 1][0] == "w" else ""
            after = toks[flat[n + 1][0]][2][:1]
            if prev not in NUMERAL and after not in NUMERAL | set("月号日点"):
                toks[t][1][k] = "yi2" if nxt.endswith("4") else "yi4" if nxt[-1] in "123" else syl
    out = ""
    for tok in toks:
        if tok[0] == "raw":
            out += tok[1]
            continue
        word = ""
        for k, sy in enumerate(tok[1]):
            mark = numbered_to_marks(sy)
            if k and mark[:1] in "aoeāáǎàōóǒòēéěè":
                word += "'"                        # nǚ'ér, Xī'ān
            word += mark
        if out and not out.endswith((" ", "(", '"', "'", "«", "~")):
            out += " "
        out += word
    s = re.sub(r"\s+([,.?!:;)»])", r"\1", re.sub(r"\s+", " ", out)).strip()
    s = re.sub(r"([(«])\s+", r"\1", s)
    if names:
        return name_pinyin(text)
    if plain:
        return s
    # capital letter at the start of each sentence (and after an opening bracket)
    return re.sub(r"(^|[.?!(]\s*)([a-zāáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ])", lambda m: m.group(1) + m.group(2).upper(), s)

def main():
    levels = load_levels()
    dialogues = []
    trans = json.loads(TRANSLATIONS.read_text(encoding="utf-8")) if TRANSLATIONS.exists() else {}
    for n in LESSONS:
        title = f"{BOOK}/Lesson {n}"
        text = fetch_wikitext(title)
        heading = re.search(r"^=\s*([^=].*?)\s*=\s*$", text, flags=re.M)
        lesson_title = clean(heading.group(1)) if heading else f"Lesson {n}"
        found = parse_dialogues(text)
        print(f"Lesson {n}: {lesson_title} - {len(found)} dialogue(s)")
        for k, d in enumerate(found, 1):
            lv, hard, top, grammar = grade(d, levels)
            lv = LEVEL_OVERRIDES.get(f"wb-{n}-{k}", lv)
            dialogues.append({
                "src": "wb", "id": f"wb-{n}-{k}", "level": lv, "kind": d["kind"], "lesson": n, "title": lesson_title, "name": d["name"],
                "lines": d["lines"], "above": hard,   # words above the dialogue's level, for a hint
                "top": top, "g": grammar,
                "url": "https://en.wikibooks.org/wiki/" + urllib.parse.quote(title.replace(" ", "_")),
            })
    for d in msu_dialogues(trans):
        d["level"], d["above"], d["top"], d["g"] = grade(d, levels)
        d["level"] = LEVEL_OVERRIDES.get(d["id"], d["level"])
        dialogues.append(d)
    if UNKNOWN_CHARS:
        print("Characters with no pinyin in the word list:", "".join(sorted(UNKNOWN_CHARS, key=UNKNOWN_CHARS.get, reverse=True)))
    data = {
        "sources": [{"id": "wb", "name": "Wikibooks: Chinese (Mandarin)", "short": "Wikibooks",
                     "url": "https://en.wikibooks.org/wiki/Chinese_(Mandarin)",
                     "license": "CC BY-SA 4.0", "licenseUrl": "https://creativecommons.org/licenses/by-sa/4.0/"}]
                   + [{"id": b["id"], "name": b["name"], "short": "MSU " + ("I" if b["id"] == "msu1" else "II"), "url": b["url"],
                       "license": "CC BY-NC 4.0", "licenseUrl": "https://creativecommons.org/licenses/by-nc/4.0/",
                       "note": "Pinyin made from the HSK word list and English drafted with AI help; neither is from the book."}
                      for b in MSU_BOOKS],
        "dialogues": dialogues,
    }
    OUTPUT.write_text("// Made by scripts/fetch_dialogues.py. Dialogues from Wikibooks (CC BY-SA 4.0) and MSU Elementary Chinese I/II (CC BY-NC 4.0); see sources.\n"
                      "window.HSK_DIALOGUES = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n",
                      encoding="utf-8")
    by_level = {}
    for d in dialogues:
        by_level[d["level"]] = by_level.get(d["level"], 0) + 1
    print(f"\n{len(dialogues)} dialogues saved to {OUTPUT}")
    print("By HSK level:", dict(sorted(by_level.items())))


def regrade():
    """Re-level the dialogues already in data/hsk_dialogues.js (after a change to the word list or COVERAGE)."""
    levels = load_levels()
    text = OUTPUT.read_text(encoding="utf-8")
    head = text[:text.index("window.HSK_DIALOGUES")]
    data = json.loads(text[text.index("{"):text.rindex("}") + 1])
    moved = []
    for d in data["dialogues"]:
        lv, hard, top, grammar = grade(d, levels)
        lv = LEVEL_OVERRIDES.get(d["id"], lv)
        if lv != d["level"]:
            moved.append(f"{d['id']} {d['level']}->{lv}")
        d["level"], d["above"], d["top"], d["g"] = lv, hard, top, grammar
    OUTPUT.write_text(head + "window.HSK_DIALOGUES = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n",
                      encoding="utf-8")
    by_level = {}
    for d in data["dialogues"]:
        by_level[d["level"]] = by_level.get(d["level"], 0) + 1
    print(f"{len(data['dialogues'])} dialogues re-levelled, {len(moved)} changed level: {' '.join(moved)}")
    print("By HSK level:", dict(sorted(by_level.items())))


if __name__ == "__main__":
    regrade() if "--regrade" in sys.argv[1:] else main()
