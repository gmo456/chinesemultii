"""
Bring the files the web pages load in line with the 2025 HSK syllabus, using data/hsk_study.db.
Browsers can't open a SQLite file from a page, but a <script> tag loads these even when
the page is opened as file://.

The site follows only the 2025 HSK syllabus lists (the same lists as data/hsk_word_list2025.tsv).

1. data/hsk_sentences.js (rewritten in place; run scripts/fetch_sentences.py first if it is missing)
     "level" = the sentence's level under the 2025 syllabus, worked out strictly: the highest
               2025 level of any listed word in it, of any character in it, and of any grammar
               point found in it (7 = band 7-9)
     "g"     = official numbers of the grammar points found (scripts/grammar_rules.py), when any
     "d"     = difficulty_score, 0-100: orders sentences from easy to hard
   Sentences with a character that is on no 2025 list, not even 7-9, are left out.
   The dataset's own "level" (GF0025-2021 standard) is not kept.

2. data/word_frequency.js  ->  window.HSK_WORD_FREQ = {"我": 7.13, ...}
     wordfreq Zipf value for every word in data/hsk_word_list2025.tsv
     (7 = extremely common, 5 = 老师, 3 = rare, 0 = not found)

3. data/grammar_points.js  ->  window.HSK_GRAMMAR = {"215": {"level": 3, "name": "把 sentence", "zh": ...}}
     the official 2025 grammar points the sentences use (data/hsk_grammar2025.csv)

4. data/strokes/: stroke order for every character in the syllabus, one file per level, plus
   data/strokes/index.js saying which file holds each character (from Make Me a Hanzi).

Run:  python -I scripts/export_study_data.py      (needs jieba only for scripts/check_grammar.py)
"""
import json
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import date
import sys
from pathlib import Path

sys.dont_write_bytecode = True                      # no __pycache__ folder in the repo
sys.path.insert(0, str(Path(__file__).resolve().parent))
from grammar_rules import POINTS, RULES, Sent, detect, grammar_level, label  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
DB = DATA / "hsk_study.db"
WORD_LIST = DATA / "hsk_word_list2025.tsv"
SENTENCES = DATA / "hsk_sentences.js"
PREFIX = "window.HSK_SENTENCES = "


def read_js_array(path, prefix):
    text = path.read_text(encoding="utf-8")
    start = text.index(prefix) + len(prefix)
    return json.loads(text[start:text.rindex(";")])


def syllabus_levels(db):
    """Sentence id -> strict 2025 level, or None if it uses a character outside the syllabus."""
    word_lv = dict(db.execute("SELECT word, hsk_level_2025 FROM words WHERE hsk_level_2025 IS NOT NULL"))
    char_lv = dict(db.execute("SELECT character, hsk_level_2025 FROM characters WHERE hsk_level_2025 IS NOT NULL"))
    levels = defaultdict(lambda: 1)
    outside = set()
    # Words that aren't on the list (names, compounds like 回家) don't count; their characters do.
    for sid, word in db.execute("SELECT sentence_id, word FROM sentence_words"):
        if word in word_lv:
            levels[sid] = max(levels[sid], word_lv[word])
    for sid, ch in db.execute("SELECT sentence_id, character FROM sentence_characters"):
        if ch in char_lv:
            levels[sid] = max(levels[sid], char_lv[ch])
        else:
            outside.add(sid)
    return {sid: (None if sid in outside else levels[sid])
            for sid, in db.execute("SELECT id FROM sentences")}


def export_sentences(db):
    levels = syllabus_levels(db)
    score = dict(db.execute("SELECT id, difficulty_score FROM sentences"))
    rows, dropped, unknown, raised = [], 0, 0, 0
    for s in read_js_array(SENTENCES, PREFIX):
        if s["id"] not in levels:
            unknown += 1                      # not in the database: can't be graded, so leave it out
            continue
        lv = levels[s["id"]]
        if lv is None:
            dropped += 1
            continue
        found = detect(Sent(s["zh"], s["t"]))
        s["level"], s["d"] = max(lv, grammar_level(found)), score[s["id"]]
        s.pop("g", None)
        if found:
            s["g"] = found
        raised += s["level"] > lv
        rows.append(s)
    SENTENCES.write_text(PREFIX + json.dumps(rows, ensure_ascii=False, separators=(",", ":")) + ";\n",
                         encoding="utf-8")
    print(f"{SENTENCES.name}: {len(rows)} sentences by 2025 level {dict(sorted(Counter(r['level'] for r in rows).items()))}")
    print(f"  left out: {dropped} with characters outside the 2025 syllabus, {unknown} not in the database")
    print(f"  grammar points found in {sum('g' in r for r in rows)}; they raise the level of {raised}")
    export_grammar(rows)


def export_grammar(rows):
    used = sorted({no for r in rows for no in r.get("g", [])}, key=int)
    points = {no: {"level": POINTS[no]["level"], "name": label(no),
                   "zh": (POINTS[no]["detail"] + " " + POINTS[no]["content"]).strip()} for no in used}
    out = DATA / "grammar_points.js"
    out.write_text("// Made by scripts/export_study_data.py: the official 2025 HSK grammar points (data/hsk_grammar2025.csv,\n"
                   "// 《HSK考试大纲》 via github.com/ofou/hsk, MIT) that sentences in hsk_sentences.js use, by official number.\n"
                   "window.HSK_GRAMMAR = " + json.dumps(points, ensure_ascii=False, separators=(",", ":")) + ";\n",
                   encoding="utf-8")
    print(f"{out.name}: {len(points)} of the {len(RULES)} detected points occur")


def export_word_frequency(db):
    zipf = dict(db.execute("SELECT word, zipf FROM words"))
    freq, missing = {}, []
    with open(WORD_LIST, encoding="utf-8") as f:
        next(f)                                           # header
        for line in f:
            cols = line.rstrip("\n").split("\t")
            if len(cols) < 3:
                continue
            word = re.sub(r"\d+$", "", cols[2].strip())   # "本1": the number only tells senses apart
            if word in zipf:
                freq[word] = zipf[word]
            else:
                missing.append(word)
    out = DATA / "word_frequency.js"
    out.write_text("// Made by scripts/export_study_data.py from data/hsk_study.db: Zipf frequency per word "
                   "(higher = more common). Source: wordfreq, data CC-BY-SA-4.0.\n"
                   "window.HSK_WORD_FREQ = " + json.dumps(freq, ensure_ascii=False, separators=(",", ":")) + ";\n",
                   encoding="utf-8")
    print(f"{out.name}: {len(freq)} words")
    if missing:
        print(f"  {len(missing)} words not in the database: {' '.join(missing[:20])}")


STROKES = DATA / "strokes"
# The word sets the Extras tab of latestversion/HSK_quizlatest.html reads (keep in step with EXTRA_SETS there).
EXTRA_SET_FILES = ["Nouns Verbs Adverbs.tsv", "Pronouns Adjective Particle.tsv", "Prepositions Idioms Conjunc.tsv",
                   "Phrases Express Demonstration.tsv", "Numbers and Measure Words.tsv", "Raw Radical File.tsv",
                   "Order HSK By Radicals.tsv"]
STROKE_CREDIT = ("// Stroke data: Make Me a Hanzi (https://github.com/skishore/makemeahanzi) graphics.txt, derived from the\n"
                 "// Arphic PL KaitiM GB and UKai fonts, under the Arphic Public License (data/strokes/ARPHICPL.TXT).\n"
                 f"// Modified {date.today().isoformat()} by scripts/export_study_data.py: only the characters of the 2025 HSK syllabus\n"
                 "// and the Extras word sets, regrouped into one file per HSK level and reformatted as JavaScript.\n"
                 "// The stroke shapes are unchanged.\n")


def export_strokes(db):
    """Stroke order per character, one file per 2025 level (L1-L7) plus "x" for characters outside the
    syllabus that the Extras word sets use. The page loads data/strokes/index.js first and fetches a
    level's file only when one of its characters is shown.
    Each character: [stroke outlines (SVG paths), medians (centre line points per stroke)]
    in a 1024 box with the y axis flipped (draw inside transform="scale(1,-1) translate(0,-900)")."""
    STROKES.mkdir(exist_ok=True)
    groups = defaultdict(dict)
    rows = db.execute("SELECT character, hsk_level_2025, strokes, medians FROM characters WHERE has_strokes = 1")
    in_tsv = set(re.findall(r"[㐀-鿿]", "".join((DATA / f).read_text(encoding="utf-8") for f in EXTRA_SET_FILES)))
    for ch, lv, strokes, medians in rows:
        name = f"L{lv}" if lv else ("x" if ch in in_tsv else None)
        if name:
            groups[name][ch] = [json.loads(strokes), json.loads(medians)]
    for name, chars in sorted(groups.items()):
        (STROKES / f"strokes_{name}.js").write_text(
            f"// Made by scripts/export_study_data.py from data/hsk_study.db.\n{STROKE_CREDIT}"
            "window.HSK_STROKES = Object.assign(window.HSK_STROKES || {}, "
            + json.dumps(chars, ensure_ascii=False, separators=(",", ":")) + ");\n", encoding="utf-8")
    index = {name: "".join(sorted(chars)) for name, chars in sorted(groups.items())}
    (STROKES / "index.js").write_text(
        f"// Made by scripts/export_study_data.py: which file in data/strokes/ holds each character.\n{STROKE_CREDIT}"
        "window.HSK_STROKE_INDEX = " + json.dumps(index, ensure_ascii=False, separators=(",", ":")) + ";\n",
        encoding="utf-8")
    sizes = {n: f"{len(c)} chars, {(STROKES / f'strokes_{n}.js').stat().st_size // 1024} KB" for n, c in sorted(groups.items())}
    print(f"strokes: {sizes}")


def main():
    db = sqlite3.connect(DB)
    export_sentences(db)
    export_word_frequency(db)
    export_strokes(db)


if __name__ == "__main__":
    main()
