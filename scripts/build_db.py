"""Build hsk_study.db: HSK sentences enriched with difficulty, frequency and stroke data.

Usage:
    python scripts/build_db.py SENTENCES_JSON MAKEMEAHANZI_DIR HSK30_DATA_DIR data/hsk_study.db
Then run scripts/export_study_data.py to refresh the files the web pages load.

Sources
  - sentences:     hsk-sentences-audio 1.2.2 (CC-BY-SA-4.0)
  - HSK lists:     hsk30 0.3.0 package data (2025 exam syllabus + GF0025-2021 standard)
  - difficulty:    hsk30.grade (95% cumulative character coverage)
  - frequency:     wordfreq (Zipf scale: 7 = extremely common, ~1 = very rare)
  - strokes:       Make Me a Hanzi (graphics.txt: Arphic Public License; dictionary.txt: LGPL)
"""
import json
import os
import sqlite3
import sys
import unicodedata

import hsk30
import wordfreq

SENT_JSON, MMH_DIR, HSK_DIR, OUT = sys.argv[1:5]


def is_hanzi(ch):
    return "一" <= ch <= "鿿" or "㐀" <= ch <= "䶿" or "\U00020000" <= ch <= "\U0002ffff"


def is_punct(tok):
    return all(unicodedata.category(c).startswith(("P", "Z", "S")) for c in tok)


def load_tsv(name, key):
    out = {}
    with open(os.path.join(HSK_DIR, name), encoding="utf-8") as f:
        for line in f:
            if line.startswith("#") or line.startswith(key + "\t"):
                continue
            parts = line.rstrip("\n").split("\t")
            if len(parts) >= 2 and parts[1].isdigit():
                out.setdefault(parts[0], int(parts[1]))
    return out


def zipf(w):
    return round(wordfreq.zipf_frequency(w, "zh"), 2)


def norm(x, lo, hi):
    return max(0.0, min(1.0, (x - lo) / (hi - lo)))


# ---------- load sources ----------
sentences = json.load(open(SENT_JSON, encoding="utf-8"))

words25 = load_tsv("hsk2025_words.tsv", "word")
words21 = load_tsv("hsk30_words.tsv", "word")
chars25 = load_tsv("hsk2025_chars.tsv", "character")
chars21 = load_tsv("hsk30_chars.tsv", "character")
write25 = load_tsv("hsk2025_writing_chars.tsv", "character")

mmh_dict, mmh_graph = {}, {}
with open(os.path.join(MMH_DIR, "dictionary.txt"), encoding="utf-8") as f:
    for line in f:
        r = json.loads(line)
        mmh_dict[r["character"]] = r
with open(os.path.join(MMH_DIR, "graphics.txt"), encoding="utf-8") as f:
    for line in f:
        r = json.loads(line)
        mmh_graph[r["character"]] = r

# ---------- schema ----------
if os.path.exists(OUT):
    os.remove(OUT)
db = sqlite3.connect(OUT)
db.executescript(
    """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE sentences (
  id TEXT PRIMARY KEY,
  hsk_level INTEGER,              -- level the dataset authors assigned (GF0025-2021 meaning; 7 = band 7-9)
  exam_level_2025 INTEGER,        -- dataset's vocab-only estimate against the 2025 exam syllabus
  graded_level_2025 INTEGER,      -- hsk30.grade, 2025 syllabus: level where 95% of characters are known (NULL = beyond the 7-9 list)
  graded_level_2021 INTEGER,      -- same, GF0025-2021 standard
  vocab_level_max INTEGER,        -- highest 2025-syllabus level among its listed words
  unlisted_words INTEGER,         -- words not on any 2025 list (names, phrases, rare words)
  rarest_word TEXT,
  rarest_word_zipf REAL,
  mean_word_zipf REAL,
  hanzi_count INTEGER,
  difficulty_score REAL,          -- 0-100 composite, see meta 'difficulty_formula'
  difficulty_rank_in_level INTEGER,  -- 1 = easiest within its hsk_level
  above_label_2021 INTEGER,       -- 1 if its characters need a higher level than hsk_level (same standard it was written for)
  recommended_level_2025 INTEGER, -- max(graded_level_2025, exam_level_2025): level for the new exam (chars + vocab; grammar not assessed)
  chinese TEXT, traditional TEXT, pinyin TEXT, pinyin_numbered TEXT,
  translation_en TEXT, topic TEXT, sentence_type TEXT,
  audio_normal TEXT, audio_slow TEXT, audio_engine TEXT
);

CREATE TABLE words (
  word TEXT PRIMARY KEY,
  hsk_level_2025 INTEGER, hsk_level_2021 INTEGER,
  zipf REAL, frequency_rank INTEGER,
  pinyin TEXT, gloss_en TEXT,
  sentence_count INTEGER
);

CREATE TABLE sentence_words (
  sentence_id TEXT, position INTEGER, word TEXT, pinyin TEXT, gloss_en TEXT,
  PRIMARY KEY (sentence_id, position)
);

CREATE TABLE characters (
  character TEXT PRIMARY KEY,
  hsk_level_2025 INTEGER,         -- recognition level, 2025 syllabus
  hsk_writing_level_2025 INTEGER, -- handwriting level, 2025 syllabus
  hsk_level_2021 INTEGER,
  zipf REAL, frequency_rank INTEGER,
  stroke_count INTEGER,
  radical TEXT, decomposition TEXT,
  pinyin TEXT,                    -- JSON array
  definition TEXT,
  etymology TEXT,                 -- JSON
  strokes TEXT,                   -- JSON array of SVG path strings, in stroke order (1024x1024 box, y flipped)
  medians TEXT,                   -- JSON array of point lists per stroke (for animation / tracing practice)
  has_strokes INTEGER,
  sentence_count INTEGER
);

CREATE TABLE sentence_characters (
  sentence_id TEXT, position INTEGER, character TEXT,
  PRIMARY KEY (sentence_id, position)
);

CREATE TABLE grammar_points (sentence_id TEXT, point TEXT);
"""
)

# ---------- sentences ----------
word_info, word_sents, char_sents = {}, {}, {}
rows, sw_rows, sc_rows, gp_rows = [], [], [], []

for s in sentences:
    sid, zh = s["id"], s["chinese"]
    toks = [t for t in s.get("tokens", []) if t.get("word") and not is_punct(t["word"])]

    g25 = hsk30.grade(zh, standard="2025").level
    g21 = hsk30.grade(zh, standard="2021").level

    lvls, zs, unlisted = [], [], 0
    rarest, rarest_z = None, 99.0
    for i, t in enumerate(toks):
        w = t["word"]
        sw_rows.append((sid, i, w, t.get("pinyin"), t.get("gloss_en")))
        word_info.setdefault(w, (t.get("pinyin"), t.get("gloss_en")))
        word_sents.setdefault(w, set()).add(sid)
        lv = words25.get(w)
        if lv:
            lvls.append(lv)
        else:
            unlisted += 1
        z = zipf(w)
        if z > 0:
            zs.append(z)
            if z < rarest_z:
                rarest, rarest_z = w, z

    han = [c for c in zh if is_hanzi(c)]
    for i, c in enumerate(han):
        sc_rows.append((sid, i, c))
        char_sents.setdefault(c, set()).add(sid)
    for c in s.get("traditional") or "":
        if is_hanzi(c):
            char_sents.setdefault(c, set())  # make sure traditional forms get a character row

    for gp in s.get("grammar_points") or []:
        gp_rows.append((sid, gp))

    au = s.get("audio") or {}
    am = s.get("audio_meta") or {}
    rows.append(
        dict(
            id=sid, hsk_level=s.get("hsk_level"), exam_level_2025=s.get("exam_vocab_level_2025"),
            graded_level_2025=g25, graded_level_2021=g21,
            vocab_level_max=max(lvls) if lvls else None, unlisted_words=unlisted,
            rarest_word=rarest, rarest_word_zipf=rarest_z if rarest else None,
            mean_word_zipf=round(sum(zs) / len(zs), 2) if zs else None,
            hanzi_count=len(han),
            chinese=zh, traditional=s.get("traditional"), pinyin=s.get("pinyin"),
            pinyin_numbered=s.get("pinyin_numbered"),
            translation_en=(s.get("translation") or {}).get("en"),
            topic=s.get("topic"), sentence_type=s.get("sentence_type"),
            audio_normal=au.get("normal"), audio_slow=au.get("slow"), audio_engine=am.get("engine"),
        )
    )

# Composite difficulty (0-100). Components are stored separately so the weights can be retuned.
FORMULA = (
    "100 * (0.45*norm(graded_level_2025,1,7) + 0.25*norm(7-rarest_word_zipf,1,6) "
    "+ 0.15*norm(7-mean_word_zipf,1,4) + 0.15*norm(hanzi_count,4,40))"
)
for r in rows:
    gl = r["graded_level_2025"] or 7
    rz = r["rarest_word_zipf"] if r["rarest_word_zipf"] is not None else 1.0
    mz = r["mean_word_zipf"] if r["mean_word_zipf"] is not None else 3.0
    r["difficulty_score"] = round(
        100 * (0.45 * norm(gl, 1, 7) + 0.25 * norm(7 - rz, 1, 6)
               + 0.15 * norm(7 - mz, 1, 4) + 0.15 * norm(r["hanzi_count"], 4, 40)), 1)
    a, g = r["hsk_level"], r["graded_level_2021"]
    r["above_label_2021"] = int(a is not None and g is not None and g > a)
    # graded_level_2025 is NULL when >5% of characters are beyond even the 7-9 list: treat as band 7
    r["recommended_level_2025"] = max(x for x in (r["graded_level_2025"] or 7, r["exam_level_2025"]) if x)

by_level = {}
for r in rows:
    by_level.setdefault(r["hsk_level"], []).append(r)
for lst in by_level.values():
    lst.sort(key=lambda r: r["difficulty_score"])
    for i, r in enumerate(lst, 1):
        r["difficulty_rank_in_level"] = i

cols = [
    "id", "hsk_level", "exam_level_2025", "graded_level_2025", "graded_level_2021", "vocab_level_max",
    "unlisted_words", "rarest_word", "rarest_word_zipf", "mean_word_zipf", "hanzi_count",
    "difficulty_score", "difficulty_rank_in_level", "above_label_2021", "recommended_level_2025",
    "chinese", "traditional",
    "pinyin", "pinyin_numbered", "translation_en", "topic", "sentence_type",
    "audio_normal", "audio_slow", "audio_engine",
]
db.executemany(
    f"INSERT INTO sentences ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
    [tuple(r[c] for c in cols) for r in rows],
)
db.executemany("INSERT INTO sentence_words VALUES (?,?,?,?,?)", sw_rows)
db.executemany("INSERT INTO sentence_characters VALUES (?,?,?)", sc_rows)
db.executemany("INSERT INTO grammar_points VALUES (?,?)", gp_rows)

# ---------- words: every sentence word + every HSK list word ----------
all_words = set(word_info) | set(words25) | set(words21)
wz = {w: zipf(w) for w in all_words}
wrank = {w: i for i, w in enumerate(sorted(all_words, key=lambda w: -wz[w]), 1)}
db.executemany(
    "INSERT INTO words VALUES (?,?,?,?,?,?,?,?)",
    [
        (w, words25.get(w), words21.get(w), wz[w], wrank[w],
         *(word_info.get(w) or (None, None)), len(word_sents.get(w, ())))
        for w in all_words
    ],
)

# ---------- characters: every sentence char + every HSK list char ----------
all_chars = {c for c in set(char_sents) | set(chars25) | set(chars21) | set(write25) if is_hanzi(c)}
cz = {c: zipf(c) for c in all_chars}
crank = {c: i for i, c in enumerate(sorted(all_chars, key=lambda c: -cz[c]), 1)}
char_rows = []
for c in all_chars:
    d, g = mmh_dict.get(c, {}), mmh_graph.get(c)
    char_rows.append(
        (
            c, chars25.get(c), write25.get(c), chars21.get(c), cz[c], crank[c],
            len(g["strokes"]) if g else None,
            d.get("radical"), d.get("decomposition"),
            json.dumps(d.get("pinyin"), ensure_ascii=False) if d.get("pinyin") is not None else None,
            d.get("definition"),
            json.dumps(d.get("etymology"), ensure_ascii=False) if d.get("etymology") else None,
            json.dumps(g["strokes"]) if g else None,
            json.dumps(g["medians"]) if g else None,
            int(bool(g)), len(char_sents.get(c, ())),
        )
    )
db.executemany(f"INSERT INTO characters VALUES ({','.join('?' * 16)})", char_rows)

# ---------- indexes + meta ----------
db.executescript(
    """
CREATE INDEX ix_s_level ON sentences(hsk_level, difficulty_rank_in_level);
CREATE INDEX ix_s_graded ON sentences(graded_level_2025);
CREATE INDEX ix_s_rec ON sentences(recommended_level_2025, difficulty_score);
CREATE INDEX ix_sw_word ON sentence_words(word);
CREATE INDEX ix_sc_char ON sentence_characters(character);
CREATE INDEX ix_w_level ON words(hsk_level_2025);
CREATE INDEX ix_c_level ON characters(hsk_level_2025);
CREATE INDEX ix_gp ON grammar_points(sentence_id);
"""
)
meta = {
    "difficulty_formula": FORMULA,
    "zipf_scale": "wordfreq Zipf: log10(frequency per billion words). 7 = 我/的, 5 = 老师, 3 = 蹒跚, 0 = not found",
    "graded_level": "hsk30 0.3.0: lowest level at which 95% of the sentence's characters are on that level's cumulative list",
    "level_7": "7 means the combined HSK 7-9 band everywhere in this database",
    "standards": "hsk_level follows GF0025-2021 (what the sentences were written for). The HSK 3.0 exam from 13 Dec 2026 uses the "
                 "smaller 2025 syllabus lists; use recommended_level_2025 to prepare for that exam.",
    "source_sentences": "hsk-sentences-audio 1.2.2 (https://github.com/no7z/hsk-sentences-audio), CC-BY-SA-4.0",
    "source_hsk_lists": "hsk30 0.3.0 package data: 2025 exam syllabus and GF0025-2021 standard",
    "source_frequency": f"wordfreq {getattr(wordfreq, '__version__', '')} (Chinese data incl. SUBTLEX-CH)",
    "source_strokes": "Make Me a Hanzi (https://github.com/skishore/makemeahanzi): graphics Arphic Public License, dictionary LGPL-3.0",
    "license_note": "The sentence data is CC-BY-SA-4.0, so a redistributed copy of this database must keep attribution and the same license.",
}
db.executemany("INSERT INTO meta VALUES (?,?)", meta.items())
db.commit()
db.execute("VACUUM")
db.close()
print("ok", len(rows), "sentences,", len(all_words), "words,", len(all_chars), "characters")
