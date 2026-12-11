# hsk_study.db

One SQLite database that links 9,931 graded Chinese sentences to difficulty scores, word and character frequency, and stroke-order data for every character used in a sentence or on an HSK list.

| Table | Rows | What it holds |
|---|---|---|
| `sentences` | 9,931 | Sentence, pinyin, English, audio paths, levels, difficulty |
| `sentence_words` | 81,768 | Each sentence split into words, with pinyin and gloss |
| `words` | 13,966 | Every word used + every HSK list word: levels, frequency |
| `sentence_characters` | 124,366 | Each sentence split into characters |
| `characters` | 4,401 | Levels, frequency, stroke count, radical, stroke-order paths |
| `grammar_points` | 1,211 | Grammar points tagged on sentences (sparse: most sentences have none) |
| `meta` | — | Formulas, standards and sources |

Level 7 always means the combined HSK 7–9 band.

## Which level column to use

The site follows only the 2025 syllabus, so the pages use the strict 2025 level described under Files. It equals
`recommended_level_2025` for every sentence that stays in.

- **`hsk_level`**: the level the dataset authors gave the sentence, under the 2021 grading standard (GF0025-2021). Against that standard the labels hold up: only 13 sentences use characters above their label (`above_label_2021 = 1`). It also reflects grammar, which the other columns don't.
- **`recommended_level_2025`**: use this to prepare for the new HSK 3.0 exam (from 13 Dec 2026). That exam uses the smaller 2025 syllabus lists, so many sentences are harder than their 2021 label. For example, 487 of 538 HSK 2 sentences need more than the 2025 HSK 2 list (411 because of their characters alone). The value is the higher of two levels: one based on the characters (`graded_level_2025`) and one based on the vocabulary (`exam_level_2025`). It does **not** take grammar into account.
- **`difficulty_score`** (0–100): a finer ordering inside a level. It combines:
  - the character level (45%)
  - how rare the rarest word is (25%)
  - the average word frequency (15%)
  - the sentence length (15%)

  Each part is stored in its own column, so you can change the weights. `difficulty_rank_in_level` is 1 for the easiest sentence in each `hsk_level`.

## Frequency

`zipf` is the wordfreq Zipf scale (log10 of occurrences per billion words). Rough reference points: 我 ≈ 7, 老师 ≈ 5.3, 跑步 ≈ 3.8, 蹒跚 ≈ 3.1, and 0 means not found. `frequency_rank` is 1 for the most common item in the table.

## Strokes

`characters.strokes` is a JSON array of SVG paths in stroke order. `medians` holds the centre line of each stroke, which you can use for animation and tracing. The coordinates use a 1024 box with the y axis flipped, so draw them like this:

```html
<svg viewBox="0 0 1024 1024">
  <g transform="scale(1, -1) translate(0, -900)">
    <path d="...strokes[0]..."/>
    <path d="...strokes[1]..."/>
  </g>
</svg>
```

Every character that appears in a sentence, and every character on the 2025 HSK lists, has stroke data. `hsk_writing_level_2025` gives the level at which the exam expects you to handwrite the character.

## Example queries

```sql
-- 20 easiest sentences for the new HSK 2 exam
SELECT chinese, pinyin, translation_en, audio_normal
FROM sentences WHERE recommended_level_2025 = 2
ORDER BY difficulty_score LIMIT 20;

-- Sentences that practise one character, easiest first
SELECT s.chinese, s.recommended_level_2025
FROM sentences s JOIN sentence_characters c ON c.sentence_id = s.id
WHERE c.character = '永' GROUP BY s.id ORDER BY s.difficulty_score;

-- Characters to learn to write at HSK 3, most common first, with strokes
SELECT character, stroke_count, radical, strokes
FROM characters WHERE hsk_writing_level_2025 = 3 ORDER BY frequency_rank;

-- HSK 4 words with no example sentence yet (gaps to fill)
SELECT word FROM words WHERE hsk_level_2025 = 4 AND sentence_count = 0 ORDER BY zipf DESC;

-- Grammar points at a level
SELECT g.point, COUNT(*) n FROM grammar_points g JOIN sentences s ON s.id = g.sentence_id
WHERE s.hsk_level = 3 GROUP BY g.point ORDER BY n DESC;
```

## Caveats

- **The audio is machine-generated** (CosyVoice 2) and has not been checked against the text. Check it before using it in the listening section.
- **Level 7 is large** (5,577 sentences, mostly long ones). Levels 1–2 are small, especially under the 2025 syllabus (150 and 157 sentences).
- **Frequency is only approximate for some entries.** For words that aren't in the frequency list as a whole, wordfreq estimates a frequency from their parts.

## Files

- `data/hsk_study.db`: the database (about 39 MB). Keep it out of git commits; it can be rebuilt.
- `scripts/build_db.py`: builds the database.
- `scripts/export_study_data.py`: brings the files the web pages load in line with the 2025 syllabus:
  - `data/hsk_sentences.js`: each sentence's `level` is set strictly by the 2025 syllabus (the highest 2025 level of any
    listed word, any character, or any grammar point found in it) and `d` is its difficulty score. `g` lists the
    official numbers of the grammar points found. Sentences with a character on no 2025 list are left out (92). The
    dataset's 2021 label is not kept.
  - `data/grammar_points.js`: name and level of each official grammar point the sentences use; the quiz shows them as a
    "Grammar:" line under the answer.
  - `data/word_frequency.js`: frequency of each word in `hsk_word_list2025.tsv`
  - `data/strokes/`: stroke order shown when Chinese text is clicked in `latestversion/HSK_quizlatest.html`. One file per 2025
    character level (`strokes_L1.js` … `strokes_L7.js`) and `strokes_x.js` for characters outside the syllabus that the
    Extras word sets use; `index.js` says which file holds each character. The page loads a file only when one of its
    characters is shown. Radicals such as 亻 and 氵 have no stroke data.

  Run it again after rebuilding the database: `python -I scripts/export_study_data.py` (no extra packages needed).

## Grammar

- `data/hsk_grammar2025.csv`: the official 2025 grammar list (593 points, HSK 1 to 7–9, each with example sentences),
  from the 《HSK考试大纲》 via [ofou/hsk](https://github.com/ofou/hsk) (MIT, `licenses/OFOU_HSK_MIT.txt`).
- `scripts/grammar_rules.py`: detectors for 89 of the points: the sentence patterns, complements, paired connectors
  and fixed frames that a word list can't see (把, 被, 是……的, V得/不 + result, 越来越, 不但……而且, A来A去 …). Points
  that are single words (难道, 因此 …) are already graded by the word list. Each rule names the official number and the
  level comes from the CSV. Where a structure has subtypes at several levels the rule takes the lowest, so a mistake
  makes a sentence look easier, not harder.
- `scripts/check_grammar.py` measures the rules (needs `pip install jieba`). Results on 11 Dec 2026:
  - every rule finds its own point in its official examples: 185 of 185 (the rules were tuned on these, so this
    mainly shows nothing is missing);
  - only 1 of 2,059 official examples gets a point above its own level (先……再 in an HSK 2 example);
  - 把 / 被 against the dataset's own tags: 103 of 104 and 18 of 19 found; random samples of the untagged ones it
    finds were all real 把 / 被 sentences;
  - the grammar raises 16 sentences; all 16 were read and are right (e.g. 忽高忽低 → HSK 7–9, 笑着看我 → HSK 3).
- Known limits: grammar is found from word patterns, not a parse, so a rare sentence can still be misread; and only
  89 of 593 points have a rule.
- `scripts/fetch_dialogues.py` uses the same rules for the dialogues and splits their text with jieba.

## Rebuilding

The build needs the source files, which aren't in this repo: the dataset's `sentences.json`, a Make Me a Hanzi checkout, and the `hsk30` package data.

```
pip install hsk30 "wordfreq[cjk]"
python scripts/build_db.py sentences.json makemeahanzi/ hsk30/data/ data/hsk_study.db
python scripts/export_study_data.py
```

The build takes about 4 seconds.

## Sources and licenses

- Sentences: [hsk-sentences-audio](https://github.com/no7z/hsk-sentences-audio) 1.2.2, licensed **CC-BY-SA-4.0**. If you share this database, keep the attribution and the same license.
- HSK lists and grading: [hsk30](https://pypi.org/project/hsk30/) 0.3.0 (2025 exam syllabus and the GF0025-2021 standard).
- Frequency: [wordfreq](https://github.com/rspeer/wordfreq).
- Grammar list: the 2025 《HSK考试大纲》 grammar points via [ofou/hsk](https://github.com/ofou/hsk), MIT.
- Strokes and character dictionary: [Make Me a Hanzi](https://github.com/skishore/makemeahanzi). The stroke graphics are under the Arphic Public License; the dictionary is LGPL-3.0. The licence texts are in `licenses/`.
