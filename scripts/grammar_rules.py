"""
Grammar points of the 2025 HSK syllabus and detectors that find them in a sentence.

Source: data/hsk_grammar2025.csv, the official grammar list (593 points, 《HSK考试大纲》 2025) from
chinesetest.cn via github.com/ofou/hsk (MIT, licenses/OFOU_HSK_MIT.txt). Every rule below names the
official point by its number ("No."), and the level always comes from that file, never from this one.

Only points that a word list can't see get a rule: sentence patterns, complements, paired connectors
and fixed frames. Points that are single words (会, 因为, 难道 ...) are already graded by the word list.

The rules are deliberately cautious. When a structure has subtypes at several levels (把 sentences
run from HSK 3 to 6), the rule takes the lowest one, so a mistake makes a sentence look easier, not
harder. scripts/check_grammar.py measures how well the rules do.

Use:
    from grammar_rules import Sent, detect, POINTS
    s = Sent("他把钱包丢了。", [("他", "tā"), ("把", "bǎ"), ("钱包", "qián bāo"), ("丢", "diū"), ("了", "le")])
    detect(s)   ->  ["215"]       (official numbers)
    POINTS["215"]["level"]  ->  3
"""
import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GRAMMAR_CSV = ROOT / "data" / "hsk_grammar2025.csv"
WORD_LIST = ROOT / "data" / "hsk_word_list2025.tsv"
LEVEL_NAMES = {"一级": 1, "二级": 2, "三级": 3, "四级": 4, "五级": 5, "六级": 6, "七-九级": 7}
CLAUSE_BREAKS = "，,；;：:。！？!?…"


def load_points():
    with open(GRAMMAR_CSV, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    return {r["No."]: {"no": r["No."], "level": LEVEL_NAMES[r["Level"]], "category": r["Subcategory"] or r["Category"],
                       "detail": r["Detail"], "content": r["Content"],
                       "examples": [e.strip() for e in r["Examples"].split("\n") if e.strip()]}
            for r in rows}


def load_pos():
    """word -> set of parts of speech from the word list (动 verb, 形 adjective, 量 measure word ...)."""
    pos = {}
    with open(WORD_LIST, encoding="utf-8") as f:
        head = f.readline().rstrip("\n").split("\t")
        i_word, i_pos = head.index("word"), head.index("part_of_speech")
        for line in f:
            c = line.rstrip("\n").split("\t")
            pos.setdefault(re.sub(r"\d+$", "", c[i_word]), set()).update(p for p in c[i_pos].split("、") if p)
    return pos


POINTS = load_points()
POS = load_pos()
LONGEST = max(map(len, POS))
NUMERALS = set("一二两三四五六七八九十百千万几零半0123456789")
DEMONSTRATIVES = set("这 那 哪 每 几 某 第 一 两 半".split())
HAN = r"[\u4e00-\u9fff]"
CJK_RUN = re.compile(HAN)
PUNCT = re.compile(r"[\s，,。．.！!？?；;：:、“”\"‘’'（）()《》【】…—\-·~～]+")


def pos_of(w):
    return POS.get(w) or (POS.get(w[:-1], set()) if w.endswith("儿") else set())


def resplit(word):
    """jieba glues words together (我先, 铁比, 说得对). A token that is not a listed word is split
    into listed words, longest first, when it splits completely; otherwise it is kept."""
    if pos_of(word) or len(word) < 2 or word in KEEP:
        return [word]
    m = re.fullmatch(r"(.+)(不|没)\1", word)            # 好不好, 去没去: A-not-A questions
    if m and pos_of(m.group(1)):
        return [m.group(1), m.group(2), m.group(1)]
    out, i = [], 0
    while i < len(word):
        for n in range(min(LONGEST, len(word) - i), 0, -1):
            if pos_of(word[i:i + n]) and (n < len(word) or i):
                out.append(word[i:i + n])
                i += n
                break
        else:
            return [word]
    return out


_jieba = None


def split_words(zh):
    """Words of a sentence that has no word split of its own (dialogues, official examples)."""
    global _jieba
    if _jieba is None:
        import jieba
        jieba.setLogLevel(60)
        _jieba = jieba
    return [p for w in _jieba.lcut(zh) if not PUNCT.fullmatch(w) for p in resplit(w)]


class Sent:
    """A sentence split into words, each with its pinyin when known, and the clause each word is in."""

    @classmethod
    def from_text(cls, zh):
        return cls(zh, [(w,) for w in split_words(zh)])

    def __init__(self, zh, tokens):
        self.zh = zh
        self.w = [t[0] for t in tokens]
        self.py = [(t[1] if len(t) > 1 else None) for t in tokens]
        breaks = [0] * (len(zh) + 1)              # clause number at each position of zh
        for k, ch in enumerate(zh):
            breaks[k + 1] = breaks[k] + (ch in CLAUSE_BREAKS)
        self.cl, pos = [], 0
        for word in self.w:
            j = zh.find(word, pos)
            j = pos if j < 0 else j
            self.cl.append(breaks[min(j, len(zh))])
            pos = j + len(word) if j >= pos else pos
        self.clauses = [c for c in re.split(f"[{CLAUSE_BREAKS}]", zh) if c]

    def pos(self, i):
        if not 0 <= i < len(self.w):
            return set()
        return pos_of(self.w[i])

    def same(self, i, j):
        return 0 <= i < len(self.w) and 0 <= j < len(self.w) and self.cl[i] == self.cl[j]

    def clause_end(self, i):
        return i == len(self.w) - 1 or self.cl[i + 1] != self.cl[i]


# ---------- rule builders ----------
KEEP = set("一下子 再也 一会儿".split())       # words jieba should keep whole: every word a rule names


def alt(spec):
    words = set(spec.split("|"))
    KEEP.update(w for w in words if len(w) > 1)
    return words


def pair(first, second, clause="any", within=None):
    """`first`, then later `second`: in the same clause, a later clause, or either."""
    A, B = alt(first), alt(second)

    def match(s):
        for i, w in enumerate(s.w):
            if w not in A:
                continue
            end = len(s.w) if within is None else min(len(s.w), i + 1 + within)
            for j in range(i + 1, end):
                if s.w[j] in B and (clause == "any" or (clause == "same") == (s.cl[j] == s.cl[i])
                                    and (clause != "later" or s.cl[j] > s.cl[i])):
                    return True
        return False
    return match


def twice(word, clause="same"):
    return pair(word, word, clause)


def seq(*parts):
    """Words right next to each other in one clause; a part is "A|B" or a test(s, i)."""
    tests = [p if callable(p) else (lambda s, i, S=alt(p): s.w[i] in S) for p in parts]

    def match(s):
        n = len(tests)
        return any(s.same(i, i + n - 1) and all(t(s, i + k) for k, t in enumerate(tests))
                   for i in range(len(s.w) - n + 1))
    return match


def chars(pattern):
    """A pattern on the characters of one clause, for frames like A来A去."""
    rx = re.compile(pattern.replace("(.)", f"({HAN})").replace("(.{1,2})", f"({HAN}{{1,2}})"))
    return lambda s: any(rx.search(c) for c in s.clauses)


def word(spec):
    S = alt(spec)
    return lambda s: any(w in S for w in s.w)


def any_of(*matchers):
    return lambda s: any(m(s) for m in matchers)


# ---------- tests on one word ----------
def is_pos(*tags):
    return lambda s, i: bool(s.pos(i) & set(tags))


def is_de(s, i):
    """得 read "de" (a complement marker), not děi (must) or dé (get)."""
    if s.w[i] != "得":
        return False
    if s.py[i]:
        return s.py[i].strip().lower() in ("de", "de5")
    nxt = s.w[i + 1] if i + 1 < len(s.w) else ""
    if nxt in ("了", "到"):                                     # 得了 / 得到: dé, to get
        return False
    if nxt == "多" and i + 2 < len(s.w) and s.w[i + 2] in ("久", "少", "长"):   # 得多久: děi, it takes
        return False
    if nxt not in DEGREE and s.pos(i + 1) & {"动", "介"} and not s.pos(i + 1) & {"形"} and not s.pos(i - 1) & {"动", "形"}:
        return False                                           # 两点得跟同事开会: děi, must
    return bool(s.pos(i - 1) & {"动", "形"}) or (i + 1 < len(s.w) and s.w[i + 1] in DEGREE)


DEGREE = set("很 太 非常 真 特别 挺 比较 更 最 十分 极 好 不 不太 越来越 相当 那么 这么 多".split())


def numeral_before(s, i):
    p = s.w[i - 1] if i > 0 else ""
    return bool(p) and (p in NUMERALS or p in DEMONSTRATIVES or "数" in s.pos(i - 1) or p[-1] in NUMERALS)


COMPLEMENTS = set("懂 完 到 见 动 了 起 下 开 清楚 清 好 及 着 上 出 回 过 住 走 去 来 明白 起来 出来 下去 进去 上去 过来 回来 下来".split())
DESCRIPTIVE = set("好 清楚 清 明白 对 多 少".split())      # 说得好 = speaks well: the 得 description


def potential_complement(s):
    """V得/不 + result, as in 听得懂, 看不清楚 (one word or three)."""
    for i, w in enumerate(s.w):
        if w not in POS and len(w) >= 3:
            m = re.fullmatch(r"(.+?)(得|不)(.+)", w)
            if (m and m.group(3) in COMPLEMENTS and m.group(1) != m.group(3) and "动" in POS.get(m.group(1), ())
                    and (m.group(2) == "不" or m.group(3) not in DESCRIPTIVE)):
                return True
        if w in ("得", "不") and s.same(i - 1, i + 1):
            v, c = s.w[i - 1], s.w[i + 1]
            if "动" in s.pos(i - 1) and v not in MODALS and c in COMPLEMENTS and c != v and (
                    w == "不" or (is_de(s, i) and c not in DESCRIPTIVE)):
                return True
    return False


def de_complement(s):
    """V/Adj + 得 + description: 玩儿得很高兴."""
    return any(w == "得" and is_de(s, i) and s.same(i - 1, i + 1) for i, w in enumerate(s.w))


def de_hen(s):
    return any(w == "得" and is_de(s, i) and s.same(i, i + 1) and s.w[i + 1] == "很" and s.clause_end(i + 1)
               for i, w in enumerate(s.w))


def ji_le(s):
    """美极了 / 累坏了: 坏了 must follow an adjective and end the clause (拉锁坏了 is just broken)."""
    def degree(i, w):
        if w in ("极了", "坏了") and i > 0 and s.same(i - 1, i):
            return w == "极了" or ("形" in s.pos(i - 1) and s.clause_end(i))
        if w in ("极", "坏") and s.same(i, i + 1) and s.w[i + 1] == "了" and i > 0 and s.same(i - 1, i):
            return w == "极" or ("形" in s.pos(i - 1) and s.clause_end(i + 1))
        return False
    return any(degree(i, w) for i, w in enumerate(s.w)) or any(
        w.endswith("坏") and len(w) > 1 and "形" in pos_of(w[:-1]) and s.same(i, i + 1) and s.w[i + 1] == "了"
        and s.clause_end(i + 1) for i, w in enumerate(s.w))


def ba_sentence(s):
    return any(w == "把" and (s.py[i] or "bǎ").startswith(("bǎ", "ba3")) and not numeral_before(s, i)
               and s.same(i, i + 1) for i, w in enumerate(s.w))


def bei_sentence(s):
    return any(w == "被" and s.same(i, i + 1) and s.w[i + 1][0] not in "子单褥窝套" for i, w in enumerate(s.w))


def is_bi(s, i):
    """比 as "than", not the verb to compete (比了三局, 比过, 比赛)."""
    return (s.w[i] == "比" and (s.py[i] or "bǐ").startswith(("bǐ", "bi3")) and s.same(i - 1, i + 1)
            and s.w[i + 1] not in ("了", "过", "着", "一比", "比"))


def bi_comparison(s):
    return any(is_bi(s, i) for i in range(len(s.w)))


STANCE = set("很 非常 十分 挺 相当 完全 特别 比较 最 太 真".split())


def shi_de(kind):
    """是 …… 的 with 的 closing the clause. "act" (HSK 2): a verb in between stresses when, where, how
    or who (我是昨天来的). "view" (HSK 3): a degree word or adjective right after 是 gives the speaker's
    view (这个问题是很简单的). 是我的 (mine) and 是新的 are neither: they are 的 phrases."""
    def match(s):
        for i, w in enumerate(s.w):
            if w != "的" or not s.clause_end(i):
                continue
            for j in range(i - 2, -1, -1):
                if s.cl[j] != s.cl[i]:
                    break
                if s.w[j] in ("是", "不是"):
                    mid = range(j + 1, i)
                    k = j + 1 + (s.w[j + 1] in ("也", "都", "还", "其实", "确实") if j + 1 < i else 0)
                    view = s.w[k] in STANCE      # 是新的 (adjective alone) is the HSK 2 的 phrase, point 128
                    if kind == "view" and view:
                        return True
                    if kind == "act" and not view and any("动" in s.pos(k) and "形" not in s.pos(k) and s.w[k] not in ("是", "有", "没有")
                                                          for k in mid):
                        return True
                    break
        return False
    return match


def yi_jiu(s):
    for i, w in enumerate(s.w):
        start = None
        if w == "一" and i + 1 < len(s.w) and not s.pos(i + 1) & {"量", "数"}:
            start = i + 2
        elif w == "一下" and i + 1 < len(s.w) and (pos_of("下" + s.w[i + 1]) or s.w[i + 1] in ("飞机", "船", "楼", "山", "车")):
            start = i + 1                    # 他一下课就…: 一 + 下课, not 看一下
        if start and any(s.w[j] == "就" and s.cl[j] == s.cl[i] for j in range(start, min(len(s.w), start + 4))):
            return True
    return False


def bu_a_bu_b(kind):
    """不A不B: two one-character adjectives is the HSK 3 frame (不大不小); a clause that opens with
    不 + verb + 不 is the HSK 5 condition (不尝不知道, 不修不安全)."""
    adj = re.compile(f"不({HAN})不({HAN})")
    verb = re.compile(f"^不({HAN})不{HAN}")

    def match(s):
        for c in s.clauses:
            if kind == "adj":
                for m in adj.finditer(c):
                    a, b = m.groups()
                    if a != b and "形" in pos_of(a) and "形" in pos_of(b):
                        return True
            else:
                m = verb.search(c)
                if (m and "动" in pos_of(m.group(1)) and "形" not in pos_of(m.group(1)) and m.group(1) not in "得能会可是要该敢肯"
                        and not pos_of("不" + m.group(1))):          # 不过不知道: 不过 is one word
                    return True
        return False
    return match


MODALS = alt("能|会|可能|可以|敢|得|是|应该|该|能够|肯|要")


def double_negative(s):
    if any(w in ("不得不", "不能不", "不会不", "不可不") for w in s.w):
        return True
    for i, w in enumerate(s.w):
        if w == "不" and s.same(i, i + 2) and s.w[i + 1] in MODALS and s.w[i + 2] in ("不", "没", "没有"):
            return True
        if w in ("没有", "没") and any(s.w[j] == "不" and s.cl[j] == s.cl[i] for j in range(i + 2, min(len(s.w), i + 4))):
            if not s.pos(i + 1) & {"副", "动"}:            # 没有 + noun + 不 ..., not 没有去 ...
                return True
        if w == "非" and any(s.w[j] in ("不可", "不行") and s.cl[j] == s.cl[i] for j in range(i + 1, len(s.w))):
            return True
    return False


def x_shi_x(s):
    return any(s.w[i + 1] == "是" and s.w[i] == s.w[i + 2] and s.w[i] != "是" and s.pos(i) & {"形", "动"}
               and s.same(i, i + 2) for i in range(len(s.w) - 2))


def v_zhe_v(s):
    """听着音乐做运动: verb + 着, an object of nouns or none, then another verb in the same clause."""
    for i in range(len(s.w) - 2):
        if s.w[i + 1] != "着" or not s.pos(i) & {"动"} or s.pos(i) & {"介"} or s.w[i] in ("沿", "顺", "朝", "向", "随", "对", "照", "接"):
            continue
        for j in range(i + 2, min(len(s.w), i + 5)):
            if not s.same(i, j):
                break
            if s.pos(j) & {"动"} and not s.pos(j) & {"名", "数", "量"}:
                return True
            if not s.pos(j) & {"名"}:
                break
    return False


# ---------- the rules: official number -> (short English name, matcher) ----------
RULES = {
    # HSK 2
    "122": ("得 complement: verb + 得 + description", de_complement),
    "131": ("比 comparison: A 比 B + adjective", bi_comparison),
    "135": ("是……的 stressing when, where, how or who", shi_de("act")),
    "139": ("虽然……，但是……", pair("虽然", "但是|但")),
    "140": ("因为……，所以……", pair("因为", "所以")),
    "141": ("一……就…… (as soon as)", yi_jiu),
    # HSK 3
    "183": ("不A不B (neither too A nor too B)", bu_a_bu_b("adj")),
    "228": ("是……的 giving the speaker's view", shi_de("view")),
    "187": ("越来越 (more and more)", any_of(word("越来越"), seq("越", "来", "越"))),
    "209": ("potential complement: verb + 得/不 + result", potential_complement),
    "210": ("adjective + 得很", de_hen),
    "211": ("adjective + 极了 / 坏了", ji_le),
    "214": ("rhetorical 不是……吗？", pair("不是", "吗", "same")),
    "215": ("把 sentence", ba_sentence),
    "218": ("被 passive", bei_sentence),
    "220": ("verb + 着 + verb (doing one thing while doing another)", v_zhe_v),
    "221": ("A 比 B + 更/还 + adjective", lambda s: any(is_bi(s, i) and any(
        s.w[j] in ("更", "还") and s.cl[j] == s.cl[i] for j in range(i + 2, len(s.w))) for i in range(len(s.w)))),
    "222": ("A 跟 B 一样", pair("跟|和|同", "一样", "same")),
    "224": ("A 不比 B", any_of(word("不比"), seq("不", "比"))),
    "230": ("先……，再/然后……", pair("先", "再|然后")),
    "231": ("或者……，或者……", twice("或者", "any")),
    "232": ("一会儿……，一会儿……", twice("一会儿", "any")),
    "233": ("又……又……", twice("又")),
    "234": ("一边……，一边……", twice("一边", "any")),
    "235": ("不但……，而且……", pair("不但", "而且")),
    "236": ("虽然……，可是……", pair("虽然|虽然说", "可是")),
    "237": ("如果……，就……", pair("如果", "就")),
    "239": ("只有……，才……", pair("只有", "才|才能")),
    "240": ("只要……，就……", pair("只要", "就")),
    # HSK 4
    "297": ("rhetorical 难道……吗？", pair("难道", "吗")),
    "308": ("跟……相比 (compared with)", pair("跟|和|与|同", "相比", "same")),
    "309": ("double negative for emphasis", double_negative),
    "310": ("不是……，而是……", pair("不是", "而是")),
    "311": ("既……，又/也……", pair("既", "又|也")),
    "312": ("一方面……，另一方面……", pair("一方面", "另一方面")),
    "313": ("首先……，其次……", pair("首先", "其次")),
    "314": ("首先……，然后……", pair("首先", "然后")),
    "317": ("不仅/不光……，还/而且……", pair("不仅|不光", "还|还有|而且|也")),
    "319": ("连……也/都…… (even)", pair("连", "也|都", "same")),
    "320": ("不是……，就是…… (either … or)", pair("不是", "就是", "later")),
    "321": ("尽管……，但是/可是……", pair("尽管", "但是|可是|但|却|还是")),
    "324": ("X是X，就是/不过…… (it is X, but …)", x_shi_x),
    "326": ("要是……，就……", pair("要是", "就")),
    "328": ("不管……，都/也……", pair("不管", "都|也")),
    "329": ("无论……，都/也……", pair("无论", "都|也")),
    "330": ("既然……，就……", pair("既然", "就")),
    "331": ("（由于）……，因此……", lambda s: any(w == "因此" and s.cl[i] > 0 for i, w in enumerate(s.w))),
    "333": ("即使……，也……", pair("即使", "也")),
    "334": ("就是……，也…… (even if)", pair("就是", "也", "later")),
    # HSK 5
    "360": ("A来A去 (doing A over and over)", chars(r"(.)来\1去")),
    "361": ("A着A着 (while doing A …)", chars(r"(.{1,2})着\1着")),
    "362": ("没A没B", chars(r"没(?![没有])(.)没(?![没有])(.)")),
    "363": ("说A就A (no sooner said than done)", chars(r"说(.)就\1")),
    "394": ("被 + 给 passive", lambda s: any(
        w in ("被", "叫", "让") and any(s.w[j] == "给" and s.cl[j] == s.cl[i] and "动" in s.pos(j + 1)
                                        and not s.pos(j + 1) & {"代", "名"} for j in range(i + 2, len(s.w) - 1))
        for i, w in enumerate(s.w))),
    "397": ("一旦……，就……", pair("一旦", "就")),
    "403": ("哪怕……，也……", pair("哪怕", "也")),
    "404": ("不但不/不但没有……，反而……", pair("不但", "反而")),
    "407": ("没有……就没有……", lambda s: pair("没有", "就")(s) and sum(w == "没有" for w in s.w) >= 2),
    "408": ("不……不…… (unless …, not …)", bu_a_bu_b("verb")),
    "409": ("再……也…… (no matter how …)", lambda s: any(
        w == "再" and any(s.w[j] == "也" and s.cl[j] == s.cl[i] for j in range(i + 2, len(s.w))) for i, w in enumerate(s.w))),
    # HSK 6
    "430": ("A这A那", chars(r"(.)这\1那")),
    "431": ("左A右B", chars(r"左(?!右)(.)右(.)")),
    "452": ("一时……一时……", twice("一时", "any")),
    "453": ("要么……，要么……", twice("要么", "any")),
    "454": ("虽……，但/可/却/也……", pair("虽", "但|可|却|也|但是|可是")),
    "455": ("凡是……，都……", pair("凡是", "都")),
    "456": ("除非……，才……", pair("除非", "才")),
    "457": ("除非……，否则/不然……", pair("除非", "否则|不然")),
    "458": ("就算……，也……", pair("就算", "也")),
    # HSK 7-9
    "484": ("爱A不A", chars(r"爱(.)不\1")),
    "485": ("半A半B", chars(r"半(?![半个天年])(.)半(.)")),
    "488": ("东A西B", chars(r"东(?![西方边北南部])(.)西(.)")),
    "489": ("非A非B", chars(r"非(.)非(.)")),
    "490": ("忽A忽B", chars(r"忽(.)忽(.)")),
    "493": ("连A带B", chars(r"连(.)带(.)")),
    "496": ("无A不B", chars(r"无(.)不(.)")),
    "497": ("无A可B", chars(r"无(.)可(.)")),
    "498": ("自A自B", chars(r"自(.)自(.)")),
    "561": ("宁可/宁愿……，也不……", pair("宁可|宁愿", "也")),
    "562": ("与其……，宁愿/宁可/不如……", pair("与其", "宁愿|宁可|不如")),
    "565": ("虽说……，但/可……", pair("虽说", "但|可|但是|可是|却")),
    "566": ("无论……与否", pair("无论", "与否")),
    "568": ("假若/假使……", word("假若|假使")),
    "569": ("幸亏/幸好……，不然/否则……", pair("幸亏|幸好", "不然|否则|要不然")),
    "570": ("纵然/纵使……，也……", pair("纵然|纵使", "也")),
    "573": ("别说……，都/也……", pair("别说", "都|也")),
    "576": ("……尚且……，（更）何况……", pair("尚且", "何况|更何况")),
    "577": ("……，更不用说……了", any_of(word("更不用说"), seq("更", "不用说"))),
    "580": ("非得……才……", pair("非得", "才")),
}
for _no in RULES:
    assert _no in POINTS, f"rule {_no} is not an official grammar point"


def detect(s):
    """Official numbers of the grammar points found in a Sent, lowest level first."""
    found = [no for no, (_, m) in RULES.items() if m(s)]
    return sorted(found, key=lambda no: (POINTS[no]["level"], int(no)))


def grammar_level(found):
    return max((POINTS[no]["level"] for no in found), default=0)


def label(no):
    return RULES[no][0]
