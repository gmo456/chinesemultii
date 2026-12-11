"""
Build data/book_glossary.js: the vocabulary tables of the MSU textbooks, with the books' own
English, for the matching game.

Source: book/Elementary-Chinese-I-1691161702.html and book/Elementary-Chinese-II-1670898408.html
        (Pressbooks exports of Elementary Chinese I and II by Wenying Zhou, Michigan State
        University Libraries, https://openbooks.lib.msu.edu/chs101/ and /chs102/).
Licence: CC BY-NC 4.0. Credit Wenying Zhou / MSU Libraries; no commercial use.

Each table row is Chinese | Pinyin | English, where the English starts with a part of speech
("pron., you"). The HSK level comes from data/hsk_word_list2025.tsv (null: not in the list).

Output: window.BOOK_GLOSSARY = [{"zh", "py", "pos", "en", "book", "lesson", "dialogue", "level", "kind"}]
        kind is "word", or "pattern" for sentence patterns such as 一边…，一边….

Run:  python scripts/extract_book_glossary.py
"""
import csv
import json
import re
import sys
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOOKS = [("I", ROOT / "book" / "Elementary-Chinese-I-1691161702.html"),
         ("II", ROOT / "book" / "Elementary-Chinese-II-1670898408.html")]
WORD_LIST = ROOT / "data" / "hsk_word_list2025.tsv"
OUTPUT = ROOT / "data" / "book_glossary.js"

# Part-of-speech labels at the start of the English: "n.", "v./n.", "adj.", "measure word", ...
# Lower case only, so "Mr. Wang" is not read as a label ("M." is the books' measure-word label).
POS = re.compile(
    r"^\s*,?\s*((?:(?:[a-z]{1,5}|M)\.\s*(?:/\s*(?:[a-z]{1,5}|M)\.\s*)*)"
    r"|noun|verb|number|numeral|interjection|expression|question word|coordinating conjunction"
    r"|conjunction|prep\. phrase|adverb|adjective|particle|pronoun|phrase|time word|modal verb"
    r"|preposition|place name|filler word)\s*[,，;]\s*")


class TableReader(HTMLParser):
    """Collects every table with the "Lesson N Dialogue M: title" heading it comes under."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.dialogue = None
        self.in_h, self.htext = None, ""
        self.tables, self.tbl, self.row, self.cell = [], None, None, None

    def handle_starttag(self, tag, attrs):
        if tag in ("h1", "h2", "h3"):
            self.in_h, self.htext = tag, ""
        elif tag == "table":
            self.tbl = {"dialogue": self.dialogue, "rows": []}
        elif tag == "tr" and self.tbl is not None:
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = ""
        elif tag == "br" and self.cell is not None:
            self.cell += " "

    def handle_endtag(self, tag):
        if tag == self.in_h:
            text = " ".join(self.htext.split())
            if re.match(r"Lesson \d+ Dialogue \d", text):
                self.dialogue = text
            self.in_h = None
        elif tag in ("td", "th") and self.cell is not None:
            self.row.append(" ".join(self.cell.split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if any(self.row):
                self.tbl["rows"].append(self.row)
            self.row = None
        elif tag == "table" and self.tbl is not None:
            self.tables.append(self.tbl)
            self.tbl = None

    def handle_data(self, data):
        if self.in_h:
            self.htext += data
        if self.cell is not None:
            self.cell += data


def load_hsk_levels():
    levels = {}
    with open(WORD_LIST, encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            word = re.sub(r"\d+$", "", row["word"].strip())
            m = re.match(r"\d+", row["level"])
            if word and m:
                levels[word] = min(levels.get(word, 99), int(m.group()))
    return levels


def split_pos(english):
    m = POS.match(english)
    if not m or not m.group(1):
        return "", english.strip(" ,")
    return m.group(1).strip().rstrip(","), english[m.end():].strip(" ,")


def clean_pinyin(py):
    py = re.sub(r"\(\s*", "(", py)
    py = re.sub(r"\s*\)", ")", py)
    return " ".join(py.split()).strip(" ,")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    levels = load_hsk_levels()
    entries = []
    for book, path in BOOKS:
        reader = TableReader()
        reader.feed(path.read_text(encoding="utf-8"))
        for table in reader.tables:
            rows = table["rows"]
            if not rows or len(rows[0]) != 3 or not re.search(r"pinyin|拼音", rows[0][1], re.I):
                continue                       # not a vocabulary table (e.g. the finals tables)
            m = re.match(r"Lesson (\d+) Dialogue (\d+)\s*:?\s*(.*)", table["dialogue"] or "")
            for zh, py, en in rows[1:]:
                zh = zh.strip()
                if not zh or not en:
                    continue
                pos, meaning = split_pos(en)
                plain = re.sub(r"[()（）]", "", zh)          # 事(儿) -> 事儿
                level = levels.get(zh) or levels.get(plain) or levels.get(re.sub(r"\(.*?\)", "", zh))
                entries.append({
                    "zh": zh,
                    "py": clean_pinyin(py),
                    "pos": pos,
                    "en": meaning,
                    "book": book,
                    "lesson": int(m.group(1)) if m else None,
                    "dialogue": f"Lesson {m.group(1)} Dialogue {m.group(2)}: {m.group(3)}".rstrip(": ") if m else "",
                    "level": level,
                    "kind": "pattern" if "…" in zh or "..." in zh else "word",
                })

    OUTPUT.write_text(
        "// Vocabulary of Elementary Chinese I and II by Wenying Zhou (Michigan State University Libraries).\n"
        "// Licence: CC BY-NC 4.0. Made by scripts/extract_book_glossary.py; do not edit by hand.\n"
        "window.BOOK_GLOSSARY = " + json.dumps(entries, ensure_ascii=False, separators=(",", ":")) + ";\n",
        encoding="utf-8")
    print(f"wrote {len(entries)} entries to {OUTPUT}")
    print("by lesson:", dict(sorted(Counter(e["lesson"] for e in entries).items())))
    print("by HSK level:", dict(sorted(Counter(e["level"] or 0 for e in entries).items())), "(0 = not in the list)")
    print("patterns:", sum(e["kind"] == "pattern" for e in entries))
    print("no part of speech:", sum(not e["pos"] for e in entries))


if __name__ == "__main__":
    main()
