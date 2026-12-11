"""
Build data/grammar_sentences.js: Chinese Grammar Wiki example sentences, levelled by the
HSK word list, for the sentence-order and matching games.

Source: UD_Chinese-Beginner, a treebank of the example sentences on the Chinese Grammar Wiki
        (AllSet Learning, https://resources.allsetlearning.com/chinese/grammar/).
        https://github.com/UniversalDependencies/UD_Chinese-Beginner
Licence: CC BY-NC-SA 3.0. Credit the Chinese Grammar Wiki (AllSet Learning) and the treebank
        authors (Modyco, Paris Nanterre University). No commercial use, including any page or app
        that earns money from ads, and anything made from it must carry the same licence.

Each sentence keeps the wiki's own English translation and grammar pattern. The treebank gives
the sentence split into words (text_orig) and pinyin for each piece; the HSK level is worked out
here from data/hsk_word_list2025.tsv: the highest level among the sentence's words.

Output: window.GRAMMAR_SENTENCES = [{"id", "level", "cefr", "zh", "py", "en", "t": [[word, pinyin], ...],
                                     "pattern", "url", "unknown": [words not in the HSK list]}]
        The same fields as data/hsk_sentences.js, plus pattern, url, cefr and unknown.

Run:  python scripts/build_grammar_sentences.py [path/to/zh_beginner-ud-test.conllu]
      With no path the file is downloaded from GitHub.
"""
import csv
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORD_LIST = ROOT / "data" / "hsk_word_list2025.tsv"
OUTPUT = ROOT / "data" / "grammar_sentences.js"
SOURCE_URL = ("https://raw.githubusercontent.com/UniversalDependencies/"
              "UD_Chinese-Beginner/master/zh_beginner-ud-test.conllu")

CJK = re.compile(r"[㐀-鿿豈-﫿]")
CEFR_FLOOR = {"A1": 1, "A2": 2, "B1": 3, "B2": 4, "C1": 5}


def read_source():
    if len(sys.argv) > 1:
        return Path(sys.argv[1]).read_text(encoding="utf-8")
    req = urllib.request.Request(SOURCE_URL, headers={"User-Agent": "hsk-quiz-fetch/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8")


# Words the HSK list only has inside a longer entry: 没 is taught with 没有, 点儿 with 一点儿.
LEVEL_ALIASES = {"没": "没有", "点儿": "一点儿", "话": "说话", "有时候": "有时", "今晚": "今天", "昨晚": "昨天"}


def load_hsk_levels():
    """word -> lowest HSK level, and word -> pinyin where the list gives it one reading only.
    "和1" style sense numbers are dropped; "7-9" counts as 7."""
    levels, readings = {}, {}
    with open(WORD_LIST, encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            word = re.sub(r"\d+$", "", row["word"].strip())
            m = re.match(r"\d+", row["level"])
            if word and m:
                levels[word] = min(levels.get(word, 99), int(m.group()))
                readings.setdefault(word, set()).add(row["pinyin"].strip())
    for word, target in LEVEL_ALIASES.items():
        if word not in levels and target in levels:
            levels[word] = levels[target]
    word_pinyin = {w: next(iter(p)) for w, p in readings.items() if len(p) == 1}
    return levels, word_pinyin


def word_level(word, levels):
    """HSK level of a word, or None. A word not in the list (星期一, 好朋友) is split into the
    longest pieces that are, so it counts as hard as its hardest piece."""
    if word in levels:
        return levels[word]
    worst, i = 0, 0
    while i < len(word):
        for j in range(len(word), i, -1):
            if word[i:j] in levels:
                worst = max(worst, levels[word[i:j]])
                i = j
                break
        else:
            return None
    return worst


def parse_blocks(text):
    for block in text.split("\n\n"):
        meta, tokens = {}, []
        for line in block.splitlines():
            if line.startswith("# ") and " = " in line:
                k, v = line[2:].split(" = ", 1)
                meta[k.strip()] = v.strip()
            elif line and line[0].isdigit():
                cols = line.split("\t")
                if len(cols) == 10 and cols[0].isdigit():
                    misc = dict(p.split("=", 1) for p in cols[9].split("|") if "=" in p)
                    tokens.append((cols[1], misc.get("Translit", "")))
        if meta.get("text") and tokens:
            yield meta, tokens


def char_pinyin(tokens):
    """One pinyin syllable per character, from the tokens' Translit ("wèn_tí" for 问题).
    These are dictionary readings with some wrong tones (都 dū, 高兴 gāoxīng): only a fallback."""
    out = []
    for form, translit in tokens:
        syl = [s for s in translit.split("_") if s]
        if len(syl) == len(form):
            out.extend(syl)
        else:                        # numbers, latin letters, punctuation: keep the text itself
            out.extend([translit if len(form) == 1 else ch for ch in form] if syl else list(form))
    return out


# Every toneless Mandarin syllable, plus "r" for erhua (点儿 = diǎnr).
SYLLABLES = set("""
a ai an ang ao ba bai ban bang bao bei ben beng bi bian biao bie bin bing bo bu ca cai can cang cao ce cen ceng
cha chai chan chang chao che chen cheng chi chong chou chu chua chuai chuan chuang chui chun chuo ci cong cou cu cuan
cui cun cuo da dai dan dang dao de dei den deng di dia dian diao die ding diu dong dou du duan dui dun duo e ei en eng
er fa fan fang fei fen feng fo fou fu ga gai gan gang gao ge gei gen geng gong gou gu gua guai guan guang gui gun guo
ha hai han hang hao he hei hen heng hong hou hu hua huai huan huang hui hun huo ji jia jian jiang jiao jie jin jing
jiong jiu ju juan jue jun ka kai kan kang kao ke kei ken keng kong kou ku kua kuai kuan kuang kui kun kuo la lai lan
lang lao le lei leng li lia lian liang liao lie lin ling liu lo long lou lu luan lun luo lv lve ma mai man mang mao me
mei men meng mi mian miao mie min ming miu mo mou mu na nai nan nang nao ne nei nen neng ni nian niang niao nie nin
ning niu nong nou nu nuan nuo nv nve o ou pa pai pan pang pao pei pen peng pi pian piao pie pin ping po pou pu qi qia
qian qiang qiao qie qin qing qiong qiu qu quan que qun ran rang rao re ren reng ri rong rou ru rua ruan rui run ruo sa
sai san sang sao se sen seng sha shai shan shang shao she shei shen sheng shi shou shu shua shuai shuan shuang shui
shun shuo si song sou su suan sui sun suo ta tai tan tang tao te teng ti tian tiao tie ting tong tou tu tuan tui tun
tuo wa wai wan wang wei wen weng wo wu xi xia xian xiang xiao xie xin xing xiong xiu xu xuan xue xun ya yan yang yao
ye yi yin ying yo yong you yu yuan yue yun za zai zan zang zao ze zei zen zeng zha zhai zhan zhang zhao zhe zhei zhen
zheng zhi zhong zhou zhu zhua zhuai zhuan zhuang zhui zhun zhuo zi zong zou zu zuan zui zun zuo m n ng hm r
""".split())


def toneless(s):
    """Same length as s: each letter without its tone mark, ü as v, lower case."""
    import unicodedata
    out = []
    for ch in s:
        if ch in "üǖǘǚǜÜ":
            out.append("v")
        else:
            out.append(unicodedata.normalize("NFD", ch)[0].lower())
    return "".join(out)


def segmentations(word, limit=12):
    """Ways to split one pinyin word ("Zhège", "yīdiǎnr") into syllables, as lists of pieces."""
    base, res = toneless(word), []

    def walk(i, acc):
        if len(res) >= limit:
            return
        if i == len(base):
            res.append(acc)
            return
        for j in range(min(len(base), i + 6), i, -1):
            piece = base[i:j]
            if piece in SYLLABLES and not (piece == "r" and not acc):
                walk(j, acc + [word[i:j]])
    walk(0, [])
    return res


def wiki_char_pinyin(translit, n_chars, fallback):
    """Split the wiki's hand-written pinyin for the sentence into one syllable per Chinese
    character. Returns None when it cannot be lined up (Arabic numbers, latin words, typos).
    Where a word splits more than one way, the split agreeing most with `fallback` wins."""
    words = [w for w in re.split(r"[^A-Za-zÀ-ɏ]+", translit.replace("'", " ").replace("’", " ")) if w]
    options = [segmentations(w) for w in words]
    if not words or any(not o for o in options):
        return None
    fb = [toneless(s) for s in fallback]
    # best[k] = (score, syllables) for the words so far using k characters
    best = {0: (0, [])}
    for opts in options:
        nxt = {}
        for k, (score, syl) in best.items():
            for seg in opts:
                k2 = k + len(seg)
                if k2 > n_chars:
                    continue
                agree = sum(1 for i, p in enumerate(seg) if k + i < len(fb) and toneless(p) == fb[k + i])
                cand = (score + agree, syl + seg)
                if k2 not in nxt or cand[0] > nxt[k2][0]:
                    nxt[k2] = cand
        best = nxt
    if n_chars not in best:
        return None
    syl = best[n_chars][1]
    syl[0] = syl[0][0].lower() + syl[0][1:]          # sentence-initial capital
    return syl


def join_syllables(syl):
    """Pinyin for one word: syllables joined, with an apostrophe before a, o, e (shí'èr)."""
    out = ""
    for s in syl:
        if out and toneless(s)[:1] in ("a", "o", "e") and s != "r":
            out += "'"
        out += s
    return out


def is_punct(ch):
    """Punctuation or a symbol such as ⋯ (not a letter, digit or Chinese character)."""
    import unicodedata
    return unicodedata.category(ch)[0] in "PSZ"


def is_opening(ch):
    """Marks that belong to the text after them: “ 《 （ ‘."""
    import unicodedata
    return unicodedata.category(ch) in ("Ps", "Pi")


def _runs(word):
    """"书，有的" -> ["书", "，", "有的"]: alternating runs of text and punctuation."""
    runs = []
    for ch in word:
        if runs and is_punct(ch) == is_punct(runs[-1][0]):
            runs[-1] += ch
        else:
            runs.append(ch)
    return runs


def build_words(meta, tokens, word_pinyin):
    """Words from text_orig with their pinyin. Punctuation is joined onto the word before it,
    so the tiles stay readable ("你好，"); the sentence-final mark stays on the last word.
    Returns (words, where the pinyin came from)."""
    chars = "".join(f for f, _ in tokens)
    words = meta.get("text_orig", "").split()
    if "".join(words) != chars:      # the word split does not match the tokens: use the tokens
        words = [f for f, _ in tokens]
    fallback = char_pinyin(tokens)
    if len(fallback) != len(chars):
        return None, None
    cjk_at = [i for i, ch in enumerate(chars) if CJK.match(ch)]
    translit = meta.get("translit", "")
    for latin in set(re.findall(r"[A-Za-z0-9]+", chars)):   # "Apple" is in both: not pinyin
        translit = re.sub(r"\b%s\b" % re.escape(latin), " ", translit)
    wiki = wiki_char_pinyin(translit, len(cjk_at), [fallback[i] for i in cjk_at])
    syl_at = dict(zip(cjk_at, wiki)) if wiki else {}

    # Split words at punctuation ("书，有的" is two words). A mark goes on the word before it,
    # except opening marks (“ 《 （), which go on the word after.
    pieces, pending = [], ""
    for w in words:
        for run in _runs(w):
            if not is_punct(run[0]):
                pieces.append(pending + run)
                pending = ""
                continue
            for ch in run:
                if pieces and not pending and not is_opening(ch):
                    pieces[-1] += ch
                else:
                    pending += ch
    if pending:
        if not pieces:
            return None, None
        pieces[-1] += pending

    out, pos = [], 0
    for w in pieces:
        idx = range(pos, pos + len(w))
        pos += len(w)
        core = "".join(chars[i] for i in idx if CJK.match(chars[i]))
        if wiki:
            py = join_syllables([syl_at[i] for i in idx if i in syl_at])
        elif core and core in word_pinyin:
            py = word_pinyin[core]
        else:
            py = join_syllables([fallback[i] for i in idx if not all(map(is_punct, fallback[i]))])
        out.append([w, py])
    return out, ("wiki" if wiki else "treebank")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    levels, word_pinyin = load_hsk_levels()
    sentences, skipped = [], {"no English": 0, "no pinyin match": 0, "too short": 0}
    from collections import Counter
    pinyin_from = Counter()
    for meta, tokens in parse_blocks(read_source()):
        en = meta.get("text_en", "").strip()
        if not en:
            skipped["no English"] += 1
            continue
        t, source = build_words(meta, tokens, word_pinyin)
        pinyin_from[source] += 1
        if t is None:
            skipped["no pinyin match"] += 1
            continue
        if len(t) < 2:
            skipped["too short"] += 1
            continue
        known, unknown = [], []
        for w, _ in t:
            core = "".join(CJK.findall(w))
            if not core:
                continue
            lv = word_level(core, levels)
            (known.append(lv) if lv is not None else unknown.append(core))
        level = max(known, default=CEFR_FLOOR.get(meta.get("level"), 1))
        sentences.append({
            "id": "cgw-" + meta.get("sent_id", str(len(sentences) + 1)),
            "level": level,
            "cefr": meta.get("level", ""),
            "zh": meta["text"],
            "py": meta.get("translit", " ".join(p for _, p in t)),
            "en": en,
            "t": t,
            "pattern": meta.get("structure", ""),
            "url": meta.get("url", ""),
            "unknown": sorted(set(unknown)),
        })
    sentences.sort(key=lambda s: (s["level"], len(s["t"])))

    OUTPUT.write_text(
        "// Chinese Grammar Wiki example sentences (AllSet Learning), via the UD_Chinese-Beginner treebank.\n"
        "// Licence: CC BY-NC-SA 3.0. Made by scripts/build_grammar_sentences.py; do not edit by hand.\n"
        "window.GRAMMAR_SENTENCES = " + json.dumps(sentences, ensure_ascii=False, separators=(",", ":")) + ";\n",
        encoding="utf-8")

    by_level = Counter(s["level"] for s in sentences)
    print(f"wrote {len(sentences)} sentences to {OUTPUT}")
    print("by HSK level:", dict(sorted(by_level.items())))
    print("with words not in the HSK list:", sum(bool(s["unknown"]) for s in sentences))
    print("skipped:", skipped)
    print("pinyin from the wiki's own pinyin:", pinyin_from["wiki"],
          "| from the word list or treebank (less reliable):", pinyin_from["treebank"])


if __name__ == "__main__":
    main()
