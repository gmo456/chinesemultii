"""
Checks how well scripts/grammar_rules.py finds grammar points. Run:  python -I scripts/check_grammar.py

1. Recall on the official examples: each rule run on the example sentences the syllabus gives for
   its own point. A miss means the rule is too narrow.
2. Grading too high: every rule run on every official example. A point found ABOVE the level of the
   example's own point is a likely false alarm (an HSK 2 example should not need HSK 5 grammar).
3. 把 / 被 against the dataset's own tags (grammar_points table in data/hsk_study.db).
4. Word splitting: jieba (plus re-splitting of unlisted words) against the dataset's hand-checked tokens, since dialogues and the official
   examples are split with jieba.
5. The sentences whose level the grammar raises, and a few sentences per rule, written to a file
   for reading (default: grammar_check_sample.txt in the temp folder; or give a path).
"""
import json
import random
import re
import sqlite3
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

sys.dont_write_bytecode = True                      # no __pycache__ folder in the repo
sys.path.insert(0, str(Path(__file__).resolve().parent))
from grammar_rules import POINTS, RULES, Sent, detect, grammar_level, label, split_words  # noqa: E402
from export_study_data import syllabus_levels  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "hsk_study.db"
SENTENCES_JS = ROOT / "data" / "hsk_sentences.js"
SAMPLE_OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.gettempdir()) / "grammar_check_sample.txt"
sys.stdout.reconfigure(encoding="utf-8")


def split(zh):
    return [(w,) for w in split_words(zh)]


def example_sentences(text):
    """An official example may hold several sentences and a dialogue (A：… B：…)."""
    text = re.sub(r"^[（(]?\d+[）)]\s*", "", text)
    text = re.sub(r"[AB甲乙]\s*[：:]", "", text)
    return text.strip()


def main():
    examples = [(no, example_sentences(e)) for no, p in POINTS.items() for e in p["examples"]]
    print(f"{len(POINTS)} official grammar points, {len(RULES)} have a rule, {len(examples)} official examples\n")

    # 1. recall on the official examples of each rule's own point
    print("1. Each rule on its own official examples")
    misses, total_hit, total_n = [], 0, 0
    for no in RULES:
        ex = [e for n, e in examples if n == no]
        hits = [e for e in ex if no in detect(Sent(e, split(e)))]
        total_hit, total_n = total_hit + len(hits), total_n + len(ex)
        misses += [(no, e) for e in ex if e not in hits]
        if len(hits) < len(ex):
            print(f"   {no} L{POINTS[no]['level']} {label(no)}: {len(hits)}/{len(ex)}")
    print(f"   overall {total_hit}/{total_n} = {total_hit / max(total_n, 1):.0%}")
    for no, e in misses:
        print(f"     missed {no}: {e}  |  {' '.join(w for w, in split(e))}")

    # 2. too-high grading on all official examples
    print("\n2. Points found above the level of the example they sit in")
    too_high = []
    for no, e in examples:
        own = POINTS[no]["level"]
        for found in detect(Sent(e, split(e))):
            if POINTS[found]["level"] > own:
                too_high.append((found, no, e))
    print(f"   {len(too_high)} of {len(examples)} examples")
    for found, no, e in too_high:
        print(f"     {found} L{POINTS[found]['level']} {label(found)}  in {no} L{POINTS[no]['level']}: {e}")

    # dataset sentences with their own tokens and pinyin
    db = sqlite3.connect(DB)
    toks = defaultdict(list)
    for sid, w, py in db.execute("select sentence_id, word, pinyin from sentence_words order by sentence_id, position"):
        toks[sid].append((w, py))
    zh = dict(db.execute("select id, chinese from sentences"))
    tags = defaultdict(set)
    for sid, point in db.execute("select sentence_id, point from grammar_points"):
        tags[point].add(sid)
    found = {sid: detect(Sent(zh[sid], toks[sid])) for sid in zh}

    # 3. 把 / 被 against the dataset tags
    print("\n3. 把 / 被 against the dataset's tags")
    for point, no in (("把字句", "215"), ("被字句", "218")):
        tagged, ours = tags[point], {sid for sid, f in found.items() if no in f}
        print(f"   {point}: tagged {len(tagged)}, found {len(ours)}, both {len(tagged & ours)}"
              f"  -> recall {len(tagged & ours) / max(len(tagged), 1):.0%}")
        for sid in sorted(tagged - ours):
            print(f"     tagged, not found: {zh[sid]}  |  {' '.join(w for w, _ in toks[sid])}")
        extra = sorted(ours - tagged)
        print(f"     found, not tagged: {len(extra)} (the dataset tags only some); a random 20 to read:")
        for sid in random.Random(2).sample(extra, min(20, len(extra))):
            print(f"       {zh[sid]}")

    # 4. jieba against the dataset tokens
    agree = sum([w for w, _ in toks[sid]] == [w for w, in split(zh[sid])] for sid in zh)
    print(f"\n4. jieba splits {agree}/{len(zh)} = {agree / len(zh):.0%} of dataset sentences exactly like the dataset")
    with_jieba = {sid: detect(Sent(zh[sid], split(zh[sid]))) for sid in zh}
    differ = [sid for sid in zh if set(with_jieba[sid]) != set(found[sid])]
    print(f"   grammar found differs in {len(differ)} sentences, e.g.")
    for sid in differ[:8]:
        print(f"     {zh[sid]}  dataset {found[sid]}  jieba {with_jieba[sid]}")

    # 5. what the grammar changes, and a sample to read
    raw = SENTENCES_JS.read_text(encoding="utf-8")
    current = {s["id"]: s for s in json.loads(raw[raw.index("["):raw.rstrip().rstrip(";").rindex("]") + 1])}
    counts = Counter(no for sid in current for no in found.get(sid, []))
    plain = syllabus_levels(db)                      # level from words and characters only
    raised = [(sid, plain[sid], grammar_level(found[sid])) for sid in current
              if grammar_level(found.get(sid, [])) > plain[sid]]
    print(f"\n5. Points found in the {len(current)} sentences of the quiz:")
    print("   " + ", ".join(f"{no} {label(no)} ×{n}" for no, n in counts.most_common()))
    print(f"   grammar raises the level of {len(raised)} sentences: "
          + ", ".join(f"{a}→{b}: {n}" for (a, b), n in sorted(Counter((a, b) for _, a, b in raised).items())))
    random.seed(1)
    sample = random.sample(raised, min(60, len(raised)))
    with open(SAMPLE_OUT, "w", encoding="utf-8") as f:
        f.write("Sentences whose level the grammar raises: read each, and mark the ones where the point is wrong.\n\n")
        for sid, old, new in sorted(sample, key=lambda x: x[0]):
            pts = ", ".join(f"{no} {label(no)} (HSK {POINTS[no]['level']})" for no in found[sid] if POINTS[no]["level"] > old)
            f.write(f"{sid}  HSK {old} -> {new}\n  {current[sid]['zh']}\n  {current[sid]['en']}\n  {pts}\n\n")
        f.write("\n\nEvery rule, up to 4 random sentences of the quiz it finds (the quiz shows these):\n\n")
        by_rule = defaultdict(list)
        for sid in current:
            for no in found.get(sid, []):
                by_rule[no].append(sid)
        for no in sorted(by_rule, key=lambda n: (POINTS[n]["level"], int(n))):
            f.write(f"{no} HSK {POINTS[no]['level']} {label(no)}  ({len(by_rule[no])} sentences)\n")
            for sid in random.sample(by_rule[no], min(4, len(by_rule[no]))):
                f.write(f"    {current[sid]['zh']}\n")
    print(f"   {len(sample)} of them, and a sample for every rule, written to {SAMPLE_OUT}")


if __name__ == "__main__":
    main()
