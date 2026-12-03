# -*- coding: utf-8 -*-
"""
护肤品详情页「设计场景」关键词库与相关性打分。

设计目标：先把明显跑题的结果筛掉，再决定是否进入 pin 详情页下载高清图，
从而大幅节省找图时间（不用下载一堆无关图再人工挑）。
"""
import re

# ---------------------------------------------------------------- 场景预设
SCENES = {
    "skincare-detail": {
        "name": "护肤品电商详情页",
        "queries": [
            "护肤品详情页设计", "化妆品详情页", "精华详情页", "面霜详情页",
            "面膜详情页", "水乳详情页", "洗面奶详情页", "防晒详情页",
            "护肤品详情长图", "日系护肤品详情页", "成分页设计",
            "品牌故事详情页", "护肤品主图", "护肤品类目详情页排版",
        ],
    },
    "ingredient": {
        "name": "成分/功效科技模块",
        "queries": [
            "护肤品成分页", "成分详情页设计", "功效对比页", "分子结构 护肤品",
            "专利成分 详情页", "配方科技感 详情页", "检测报告 详情页",
        ],
    },
    "brand-story": {
        "name": "品牌故事/调性模块",
        "queries": [
            "品牌故事 详情页", "护肤品牌故事页", "品牌调性 长图",
            "植物护肤 详情页", "天然有机 护肤品详情页",
        ],
    },
    "style-minimal": {
        "name": "极简/日系风格",
        "queries": [
            "日系护肤品详情页", "极简风 详情页设计", "留白排版 护肤品",
            "莫兰迪 护肤品详情页", "简约 详情长图",
        ],
    },
    "style-luxury": {
        "name": "黑金/奢华风格",
        "queries": [
            "黑金 护肤品详情页", "奢华 化妆品详情页", "高级感 详情页设计",
            "大牌风 护肤品长图",
        ],
    },
    "style-fresh": {
        "name": "清爽/水感/蓝白风格",
        "queries": [
            "清爽感 护肤品详情页", "蓝白 化妆品详情页", "水元素 护肤品",
            "玻璃质感 详情页", "补水保湿 详情页设计",
        ],
    },
    "product-shot": {
        "name": "产品精修/场景图",
        "queries": [
            "护肤品产品精修图", "化妆品静物摄影", "护肤品 场景图",
            "精华瓶 产品摄影", "护肤品 质感背景",
        ],
    },
}

# ---------------------------------------------------------------- 词库
CATEGORY = [
    "护肤", "护肤品", "精华", "面霜", "面膜", "水乳", "洁面", "洗面奶",
    "防晒", "唇膏", "润唇", "身体乳", "卸妆", "眼霜", "爽肤水", "原液",
    "精油", "乳液", "美妆", "化妆品", "彩妆", "精华液", "精华水", "面霜",
    "保湿", "补水", "修护", "抗老", "美白", "控油", "舒缓", "敏感肌",
]
DETAIL_PAGE = [
    "详情页", "详情长图", "长图", "详情页设计", "产品详情", "电商详情",
    "淘宝详情", "天猫详情", "主图", "海报", "banner", "排版", "版式",
    "设计", "页面", "专题页", "kv", "详情图", "商详", "长图设计",
]
MODULE = [
    "成分", "功效", "卖点", "品牌故事", "使用步骤", "使用方法", "对比",
    "质检", "专利", "背书", "检测报告", "原料", "萃取", "配方", "科技",
    "分子", "临床", "数据", "核心成分", "成分表", "产品信息",
]
STYLE = [
    "日系", "极简", "简约", "黑金", "奢华", "高级感", "清爽", "蓝白",
    "科技感", "天然", "植物", "有机", "留白", "莫兰迪", "国风", "粉色",
    "渐变", "水元素", "玻璃", "质感", "少女", "干净", "通透",
]
# 明确跑题：命中即判负（这些是从实际抓取结果里总结出来的噪声）
NEGATIVE = [
    "劳动仲裁", "法律咨询", "律师", "招聘", "房产", "房地产", "汽车",
    "菜谱", "美食", "装修", "婚纱", "游戏", "动漫", "简历", "收纳柜",
    "床垫", "书包", "儿童玩具", "数码", "手机壳", "电脑", "法律",
    "招聘海报", "会议", "党建", "政府", "医疗宣传", "保险", "金融",
    "ppt模板", "图标", "icon", "ui设计", "logo", "字体设计",
]
NOISE_RE = re.compile(r"^[\d\s\-_.,a-f0-9]{6,}$", re.I)


def expand_queries(user_keywords, scene="skincare-detail", max_queries=10):
    """
    把用户给的产品关键词扩展成一组适合花瓣搜索的查询词。
    用户关键词 + 场景修饰词的组合，再加场景预设兜底。
    """
    scene_cfg = SCENES.get(scene, SCENES["skincare-detail"])
    kws = [k.strip() for k in (user_keywords or []) if k.strip()]
    out = []
    # 1. 用户原词优先
    for k in kws:
        out.append(k)
    # 2. 用户词 × 详情页场景修饰
    for k in kws[:5]:
        for suffix in ["详情页设计", "详情页", "详情长图"]:
            q = f"{k} {suffix}"
            if q not in out:
                out.append(q)
    # 3. 场景预设补齐
    for q in scene_cfg["queries"]:
        if q not in out:
            out.append(q)
        if len(out) >= max_queries:
            break
    return out[:max_queries]


def score(title, user_keywords=None, w=0, h=0, scene="skincare-detail"):
    """
    返回 (分数, 命中词, 判定说明)。分数 >= 3 视为符合设计场景。
    """
    t = (title or "").lower()
    kws = [k.strip().lower() for k in (user_keywords or []) if k.strip()]
    hits = []
    s = 0.0

    # 跑题直接判负
    neg = [n for n in NEGATIVE if n in t]
    if neg:
        return -10, neg, "跑题:" + "/".join(neg[:2])

    # 用户关键词命中（最高权重）
    for k in kws:
        if k and k in t:
            s += 4
            hits.append(k)
        elif k and len(k) >= 2:
            # 部分命中：关键词里的核心字（如"保湿精华" -> "保湿"/"精华"）
            parts = [p for p in re.split(r"[\s,，、/]+", k) if len(p) >= 2]
            for p in parts:
                if p in t:
                    s += 2
                    hits.append(p)
                    break
    s = min(s, 8)

    for group, weight, cap in [(CATEGORY, 2, 4), (DETAIL_PAGE, 2, 4),
                               (MODULE, 1.5, 3), (STYLE, 1, 2)]:
        got = 0
        for word in group:
            if word in t:
                hits.append(word)
                got += weight
                if got >= cap:
                    break
        s += min(got, cap)

    # 无效标题
    if not t or NOISE_RE.match(t.strip()):
        s -= 2
    # 无意义的外文乱码（长串英文字母）
    if re.search(r"[a-z]{18,}", t) and not any(k in t for k in kws):
        s -= 2

    # 图片规格：护肤品详情页以竖版长图为主
    if w and h:
        ratio = h / max(w, 1)
        if ratio >= 1.5:
            s += 2
        elif ratio >= 1.2:
            s += 1
        elif ratio < 0.85:
            s -= 1
        if w < 500 or h < 500:
            s -= 1

    reason = "命中:" + "/".join(dict.fromkeys(hits))[:60] if hits else "无明确命中"
    return round(s, 1), list(dict.fromkeys(hits)), reason
