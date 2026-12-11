# Licences for third-party data

The licence files in this folder are copied unchanged from their projects.

| File | Covers |
|---|---|
| `ARPHICPL.TXT` | Stroke graphics (outlines and centre lines) from Make Me a Hanzi `graphics.txt`, derived from the Arphic PL KaitiM GB and UKai fonts. Used in `data/strokes/*.js` (a copy of this licence is also kept there) and in the `strokes` and `medians` columns of `data/hsk_study.db`. |
| `MAKEMEAHANZI_LGPL.txt` | Character dictionary data from Make Me a Hanzi `dictionary.txt` (LGPL-3.0, with the Unicode notice for Unihan data). Used in the `radical`, `decomposition`, `pinyin`, `definition` and `etymology` columns of the `characters` table in `data/hsk_study.db`. |
| `MAKEMEAHANZI_COPYING.txt` | Make Me a Hanzi's own note on which licence covers which of its files. |
| `OFOU_HSK_MIT.txt` | The 2025 HSK grammar list in `data/hsk_grammar2025.csv`, from [ofou/hsk](https://github.com/ofou/hsk) (MIT). |

**How the stroke data was changed:** `scripts/export_study_data.py` takes the strokes and centre lines from
`data/hsk_study.db` (built from `graphics.txt` by `scripts/build_db.py`), keeps only characters in the 2025 HSK
syllabus and the Extras word sets, and regroups them into one JavaScript file per HSK level. The shapes themselves are
not changed. Each file's header states this and the date it was made.

Other sources (sentences, word frequency) are credited in `data/hsk_study_README.md` and on the quiz page.
