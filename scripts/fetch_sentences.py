"""
Download the HSK example sentences from Hugging Face and save a trimmed copy
that the quiz page can load straight from disk (even when opened as file://).

Source: https://huggingface.co/datasets/no7z/hsk-sentences-audio
API:    https://datasets-server.huggingface.co/rows?dataset=no7z%2Fhsk-sentences-audio&config=default&split=train&offset=0&length=100

Output: C:\\chinesemulti\\data\\hsk_sentences.js  ->  window.HSK_SENTENCES = [...]
Each sentence: {"id", "level", "zh", "py", "en", "t": [[word, pinyin], ...]}

Run:  python scripts/fetch_sentences.py
Then: python scripts/export_study_data.py   (sets the 2025 syllabus levels; the dataset's own levels use the 2021 standard)
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

API = ("https://datasets-server.huggingface.co/rows"
       "?dataset=no7z%2Fhsk-sentences-audio&config=default&split=train&offset={offset}&length={length}")
PAGE = 100                      # the API returns at most 100 rows per request
OUTPUT = Path(__file__).resolve().parent.parent / "data" / "hsk_sentences.js"
PARTIAL = OUTPUT.with_suffix(".partial.json")   # lets a rate-limited run resume where it stopped


def get_page(offset):
    url = API.format(offset=offset, length=PAGE)
    req = urllib.request.Request(url, headers={"User-Agent": "hsk-quiz-fetch/1.0"})
    for attempt in range(7):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except Exception as e:                       # rate limit or network hiccup: back off and retry
            wait = min(5 * 2 ** attempt, 120)
            print(f"  offset {offset}: {e} (retrying in {wait}s)")
            time.sleep(wait)
    sys.exit(f"ERROR: could not fetch rows at offset {offset}")


def trim(row):
    return {
        "id": row["id"],
        "level": row["hsk_level"],
        "zh": row["chinese"],
        "py": row["pinyin"],
        "en": (row.get("translation") or {}).get("en", ""),
        "t": [[tok["word"], tok["pinyin"]] for tok in row.get("tokens") or []],
    }


def main():
    rows = json.loads(PARTIAL.read_text(encoding="utf-8")) if PARTIAL.exists() else []
    total = get_page(0)["num_rows_total"]
    print(f"{total} sentences in the dataset, {len(rows)} already downloaded")

    for offset in range(len(rows), total, PAGE):
        rows += [trim(r["row"]) for r in get_page(offset)["rows"]]
        PARTIAL.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        print(f"  {len(rows)}/{total}", end="\r", flush=True)
        time.sleep(1.5)                              # be polite to the free API

    rows = [r for r in rows if r["zh"] and r["en"] and r["t"]]
    OUTPUT.write_text("window.HSK_SENTENCES = " + json.dumps(rows, ensure_ascii=False, separators=(",", ":")) + ";\n",
                      encoding="utf-8")
    PARTIAL.unlink()
    print(f"\nSaved {len(rows)} sentences to {OUTPUT}")


if __name__ == "__main__":
    main()
