"""Tag the 300 HSK 3.0 Level 1 words with a topic group for mini-games.

Groups follow the official 2025 HSK syllabus topic list (话题大纲, 一级), from
chinesetest.cn/syllabus (mirrored at github.com/ofou/hsk, 话题.csv). The syllabus
names topics but does not assign words to them, so the word -> group mapping
below is our own draft. Grammar/function words have no syllabus topic and get
their own groups.

Usage: python scripts/tag_hsk1_topics.py
Writes data/hsk1_topics.tsv and data/hsk1_topics.js (used by webfile/HSK_topicsortedlevel1.html)
"""
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "hsk_word_list2025.tsv"
OUT = ROOT / "data" / "hsk1_topics.tsv"
OUT_JS = ROOT / "data" / "hsk1_topics.js"

# id: (english name, chinese name, official syllabus topic it draws from)
GROUPS = {
    "g01": ("Greetings & courtesy", "问候与礼貌", "日常生活/交往/基本礼貌行为、简单互动行为"),
    "g02": ("Family, people & pets", "家人与朋友", "基本信息/个人信息"),
    "g03": ("Pronouns", "人称代词", "基本信息/个人信息"),
    "g04": ("Numbers & measure words", "数字与量词", "基本信息/事件信息（号码）"),
    "g05": ("Days, dates & weather", "日期与天气", "基本信息/事件信息（日期）、环境信息/天气"),
    "g06": ("Clock & times of day", "钟点与时段", "基本信息/事件信息（时间）"),
    "g07": ("Daily routine & health", "起居与健康", "日常生活/医疗健康；日常起居"),
    "g08": ("Places & directions", "地点与方位", "基本信息/事件信息（地点、方位）"),
    "g09": ("Transport & getting around", "交通出行", "日常生活/交通出行"),
    "g10": ("Food & drink", "饮食", "日常生活/饮食；文化与传统/饮食文化"),
    "g11": ("Shopping & money", "购物", "日常生活/购物"),
    "g12": ("Things & describing them", "物品与描述", "基本信息/物品信息"),
    "g13": ("Leisure & hobbies", "休闲", "日常生活/休闲"),
    "g14": ("Classroom & language", "学习与语言", "教育情况/学习情况"),
    "g15": ("School & work", "学校与工作", "教育情况/校园生活；职场生活"),
    "g16": ("Feelings & wishes", "意愿感受", "日常生活/交往/意愿感受"),
    "g17": ("Question words", "疑问词", "（语法）"),
    "g18": ("Core grammar words", "常用虚词", "（语法）"),
    "g19": ("Everyday verbs & amounts", "常用动词与数量", "（语法）"),
}

# Keys are the word as written in hsk_word_list2025.tsv (including 1/2 suffixes).
WORDS = {
    "g01": "你好 您 再见 谢谢 不客气 对不起 没关系 没事 请 请问 喂1 认识",
    "g02": "爸爸 妈妈 哥哥 姐姐 弟弟 妹妹 儿子 女儿 孩子 家人 家 朋友 男朋友 女朋友 "
           "男 女 女士 先生 人 小朋友 名字 叫 岁 国 中国 狗 猫",
    "g03": "我 你 他 她 它 我们 你们 他们 她们 它们 大家 们",
    "g04": "一 二 三 四 五 六 七 八 九 十 零 百 千 两1 半 一半 第 个 本1 件 口 只",
    "g05": "年 月 日 号 天 星期 星期日 星期天 今天 明天 昨天 今年 明年 去年 "
           "天气 冷 热 下雨 雨 雪",
    "g06": "现在 时候 时间 小时 分钟 分 点1 早上 上午 中午 下午 晚上 白天 早 晚",
    "g07": "起床 睡 睡觉 休息 忙 病 生病 看病 医生 医院",
    "g08": "上 下 前 后 里 外 外边 边 这 那 这里 这儿 那里 那儿 这边 那边 "
           "这个 那个 这些 那些 在 住",
    "g09": "车 出租车 火车 飞机 开 开车 坐 去 来 到 回 找",
    "g10": "吃 喝 饭 米饭 菜 茶 水 牛奶 面包 面条儿 包子 饺子 鸡蛋 苹果 水果 "
           "早饭 午饭 晚饭 做饭 好吃 饭店",
    "g11": "买 卖 钱 块 元 贵 便宜 商店 超市 书店 店",
    "g12": "东西 杯子 桌子 椅子 房间 电话 手机 电脑 书 衣服 穿 大 小 多 少 新 好 "
           "好看 漂亮",
    "g13": "看 看见 听 听见 唱 歌 玩 好玩儿 好听 电视 电影 电影院 打电话",
    "g14": "学 学习 课 上课 下课 汉语 汉字 中文 字 写 读 读书 说 说话 问 问题",
    "g15": "学生 学校 老师 同学 上学 大学 大学生 小学 小学生 中学 中学生 工作 公司 "
           "上班 下班 事",
    "g16": "爱 喜欢 想 要 高兴 觉得 真 非常 太 很 有点儿 会1 能 可以 知道",
    "g17": "什么 谁 哪 哪个 哪里 哪儿 哪些 几 多少 怎么 怎么样 吗 呢",
    "g18": "的 了 吧 不 不要 没有 都 也 还 再 和1 正在",
    "g19": "是 有 做 给 见 对 有的 有些 些 一些 一点儿 一下",
}


def page_word(word):
    """The word as the quiz pages show it: "本1" -> "本" (the number only tells dictionary senses apart)."""
    return re.sub(r"\d+$", "", word)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    with SRC.open(encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f, delimiter="\t") if r["level"] == "1"]
    level1 = {r["word"]: r for r in rows}

    word_group = {}
    for gid, words in WORDS.items():
        for w in words.split():
            if w in word_group:
                sys.exit(f"{w} is in both {word_group[w]} and {gid}")
            if w not in level1:
                sys.exit(f"{w} ({gid}) is not an HSK 1 word")
            word_group[w] = gid

    missing = [w for w in level1 if w not in word_group]
    if missing:
        sys.exit(f"untagged words: {' '.join(missing)}")

    with OUT.open("w", encoding="utf-8", newline="") as f:
        out = csv.writer(f, delimiter="\t", lineterminator="\n")
        out.writerow(["word_index", "word", "pinyin", "group_id", "group_en",
                      "group_zh", "syllabus_topic"])
        for r in rows:
            gid = word_group[r["word"]]
            out.writerow([r["word_index"], r["word"], r["pinyin"], gid, *GROUPS[gid]])

    # Same data for the quiz page, which loads it with a <script> tag (works from file://).
    data = {
        "groups": [{"id": gid, "en": en, "zh": zh} for gid, (en, zh, _) in GROUPS.items()],
        "words": {page_word(r["word"]): word_group[r["word"]] for r in rows},
    }
    if len(data["words"]) != len(rows):
        sys.exit("two HSK 1 words look the same once their sense number is dropped")
    OUT_JS.write_text(
        "// Made by scripts/tag_hsk1_topics.py from the HSK 1 topic groups. Do not edit by hand.\n"
        "window.HSK1_TOPICS = " + json.dumps(data, ensure_ascii=False) + ";\n",
        encoding="utf-8")

    counts = Counter(word_group.values())
    for gid, (en, zh, _) in GROUPS.items():
        print(f"{gid} {counts[gid]:3d}  {zh}  {en}")
    print(f"total {sum(counts.values())} -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
