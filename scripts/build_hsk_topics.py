"""Build data/hsk_topics.js: topics and subtopics for HSK 2-6, used by webfile/HSK_topicsortedlevel1.html.

Inputs (both in data/, both safe to edit by hand):
  hsk_topic_schema.json  official HSK 3.0 (2025) syllabus topics per level (话题大纲, from
                         chinesetest.cn/syllabus via github.com/ofou/hsk), with English names, plus a
                         "General words" topic per level for words with no theme
  hsk_topic_tags.tsv     one row per word: word_index, level, word, pinyin, subtopic_id
                         (a word that returns at a higher level with a new sense keeps its
                         word_index, so a row is identified by level + word_index)
                         (first drafted with AI help, then checked by script; correct any row by hand)

The page gets game-sized groups:
  - topics with fewer than MIN_GROUP words go together into one "Other topics" switch
  - a topic with at most SMALL_TOPIC words has one switch and no subtopics
  - a subtopic with fewer than MIN_GROUP words joins the topic's "Other" subtopic
    (or, if that would still be too small, the topic's largest subtopic)
  - a subtopic with more than MAX_GROUP words is split into parts of about PART_SIZE words

Usage: python scripts/build_hsk_topics.py
"""
import csv
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "data" / "hsk_topic_schema.json"
TAGS = ROOT / "data" / "hsk_topic_tags.tsv"
WORDS = ROOT / "data" / "hsk_word_list2025.tsv"
OUT_JS = ROOT / "data" / "hsk_topics.js"

SMALL_TOPIC = 24
MIN_GROUP = 4      # a drag-and-drop round needs four words
MAX_GROUP = 30
PART_SIZE = 20


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    schema = {lv: v for lv, v in json.loads(SCHEMA.read_text(encoding="utf-8")).items() if not lv.startswith("_")}

    # Check the tags against the word list and the schema: every word once, every id real.
    with WORDS.open(encoding="utf-8") as f:
        words = {}
        for r in csv.DictReader(f, delimiter="\t"):
            lv = re.match(r"\d+", r["level"])
            if lv:
                words[(lv.group(), r["word_index"])] = r
    with TAGS.open(encoding="utf-8") as f:
        tags = list(csv.DictReader(f, delimiter="\t"))
    errors = []
    seen = Counter((t["level"], t["word_index"]) for t in tags)
    errors += [f"HSK {lv} word_index {i} is tagged {n} times" for (lv, i), n in seen.items() if n > 1]
    sub_ids = {lv: {s["id"] for t in lvl["topics"] for s in t["subtopics"]} for lv, lvl in schema.items()}
    for t in tags:
        w = words.get((t["level"], t["word_index"]))
        if not w:
            errors.append(f"HSK {t['level']} word_index {t['word_index']} is not in {WORDS.name}")
        elif w["word"] != t["word"]:
            errors.append(f"word_index {t['word_index']}: {t['word']} in tags, {w['word']} in word list")
        if t["subtopic_id"] not in sub_ids.get(t["level"], ()):
            errors.append(f"word_index {t['word_index']} ({t['word']}): unknown subtopic {t['subtopic_id']} for level {t['level']}")
    for (lv, i), w in words.items():
        if lv in schema and (lv, i) not in seen:
            errors.append(f"HSK {lv} word_index {i} ({w['word']}) has no tag")
    if errors:
        print("\n".join(errors[:50]))
        sys.exit(f"{len(errors)} problem(s) in {TAGS.name}")

    by_sub = defaultdict(list)
    for t in sorted(tags, key=lambda t: int(t["word_index"])):
        by_sub[t["subtopic_id"]].append(t)

    out = {}
    for lv, lvl in schema.items():
        topics_out, word_map = [], {}
        # Themed topics too small for a game of their own share one "Other topics" switch.
        topics = []
        misc = {"id": f"L{lv}-misc", "en": "Other topics", "zh": "其他话题", "subtopics": [], "names": []}
        for topic in lvl["topics"]:
            n = sum(len(by_sub.get(s["id"], [])) for s in topic["subtopics"])
            if 0 < n < MIN_GROUP and not topic["id"].endswith("-gen"):
                misc["subtopics"] += topic["subtopics"]
                misc["names"].append(topic["en"])
            elif n:
                topics.append(topic)
        misc_n = sum(len(by_sub.get(s["id"], [])) for s in misc["subtopics"])
        gen = next((t for t in topics if t["id"].endswith("-gen")), None)
        if misc_n >= MIN_GROUP or (misc_n and not gen):
            misc["en"] = "Other topics (" + ", ".join(misc["names"]) + ")" if len(misc["names"]) <= 3 else "Other topics"
            topics.insert(topics.index(gen) if gen else len(topics), misc)
        elif misc_n:
            # Still too few for a game: they join General words, whose small-group rule places them.
            gen = dict(gen, subtopics=gen["subtopics"] + misc["subtopics"])
            topics = [gen if t["id"] == gen["id"] else t for t in topics]
        for topic in topics:
            subs = [(s, by_sub.get(s["id"], [])) for s in topic["subtopics"]]
            total = sum(len(ws) for _, ws in subs)
            if not total:
                continue
            if total <= SMALL_TOPIC:
                groups = [(topic["id"], topic["en"], topic["zh"], [w for _, ws in subs for w in ws])]
            else:
                big = [(s, ws) for s, ws in subs if len(ws) >= MIN_GROUP]
                small = [w for s, ws in subs if 0 < len(ws) < MIN_GROUP for w in ws]
                groups = [(s["id"], s["en"], s["zh"], ws) for s, ws in big]
                if len(small) >= MIN_GROUP or not groups:
                    groups.append((topic["id"] + "-other", "Other " + topic["en"].lower(), "其他", small))
                elif small:
                    i = max(range(len(groups)), key=lambda k: len(groups[k][3]))
                    gid, en, zh, ws = groups[i]
                    groups[i] = (gid, en, zh, sorted(ws + small, key=lambda t: int(t["word_index"])))
                # Split subtopics too big for one game into parts.
                split = []
                for gid, en, zh, ws in groups:
                    if len(ws) <= MAX_GROUP:
                        split.append((gid, en, zh, ws))
                        continue
                    n = math.ceil(len(ws) / PART_SIZE)
                    size = math.ceil(len(ws) / n)
                    for k in range(n):
                        split.append((f"{gid}-p{k+1}", f"{en} · part {k+1} of {n}", zh, ws[k*size:(k+1)*size]))
                groups = split
            entry = {"id": topic["id"], "en": topic["en"], "zh": topic["zh"], "subs": []}
            for gid, en, zh, ws in groups:
                entry["subs"].append({"id": gid, "en": en, "zh": zh})
                # Keyed by "word|pinyin" as in the word list: 花1 (to spend) and 花2 (flower) both
                # show as 花, and 过 is in HSK 2 twice (guò, guo), in different topics.
                for w in ws:
                    key = w["word"] + "|" + w["pinyin"]
                    if key in word_map:
                        sys.exit(f"HSK {lv}: {key} is in the word list twice")
                    word_map[key] = gid
            topics_out.append(entry)
        out[lv] = {"topics": topics_out, "words": word_map}
        sizes = [len([1 for g in word_map.values() if g == s["id"]]) for t in topics_out for s in t["subs"]]
        print(f"HSK {lv}: {len(word_map)} words, {len(topics_out)} topics, {len(sizes)} switches, "
              f"group size {min(sizes)}-{max(sizes)}")

    OUT_JS.write_text(
        "// Made by scripts/build_hsk_topics.py from data/hsk_topic_schema.json and data/hsk_topic_tags.tsv.\n"
        "// Do not edit by hand: edit those files and run the script again.\n"
        "window.HSK_TOPICS = " + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";\n",
        encoding="utf-8")
    print(f"-> {OUT_JS.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
