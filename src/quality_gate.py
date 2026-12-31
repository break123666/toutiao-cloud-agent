"""Pre-publish quality gate to catch AI slop, watery filler, and compliance violations BEFORE publishing."""

from __future__ import annotations

import re
import unicodedata

BANNED_TITLE_WORDS: tuple[str, ...] = (
    "震惊",
    "速看",
    "一文读懂",
    "干货满满",
    "深度好文",
    "重磅来袭",
    "你绝对想不到",
    "看哭了",
)

# 标题严禁藏主语：头条推荐系统靠标题抽实体关键词做冷启动，用“巨头/大厂/某平台”替代具体名字会直接判死
VAGUE_TITLE_SUBJECTS: tuple[str, ...] = (
    "巨头",
    "大厂",
    "大平台",
    "头部平台",
    "某平台",
    "某公司",
    "某企业",
    "某品牌",
    "某银行",
    "某车企",
    "某巨头",
    "这家公司",
    "这家企业",
    "这家平台",
    "业内龙头",
    "行业龙头",
)

AI_SLOP_PHRASES: tuple[str, ...] = (
    "综上所述",
    "总而言之",
    "值得注意的是",
    "不得不说",
    "重塑格局",
    "深远影响",
    "生态重构",
    "随着时代的发展",
    "随着社会的发展",
    "由此可见",
    "毫无疑问",
    "令人深思",
    "引发广泛关注",
    "未来可期",
    "赋能",
    "抓手",
    "颠覆性",
    "至关重要",
)

STOCK_ADVICE_REDLINES: tuple[str, ...] = (
    "建议买入",
    "满仓抄底",
    "目标价",
    "抓紧上车",
    "闭眼买入",
    "赶紧抄底",
    "强烈推荐买入",
)


# 30-50岁普通人饭桌上绝不会说的财报/宏观黑话（标题硬拦截，必须翻译成“进账/流水/赚了亏了/发不出工资/卖不掉”等大白话）
TITLE_JARGON_BLOCKLIST: tuple[str, ...] = (
    "现金流",
    "毛利率",
    "净利率",
    "市盈率",
    "净息差",
    "归母",
    "扣非",
    "同比",
    "环比",
    "社零",
    "住户贷款",
    "边际缓和",
    "流动性",
    "资产负债表",
    "估值修复",
)

# 允许在中文语境中自然出现的少量通用缩写（其余长英文词一律按“生僻洋名”计数拦阻）
ALLOWED_ENGLISH_TOKENS: frozenset[str] = frozenset({
    "AI", "APP", "GDP", "CPI", "PPI", "IPO", "ETF", "SUV", "MPV", "ABS",
    "CEO", "CFO", "CTO", "VIP", "PPT", "PDF", "USB", "GPS", "WiFi", "WIFI",
    "ICU", "CT", "MRI", "USD", "RMB", "CNY", "WTI", "OPEC", "NATO",
    "Meta", "Apple", "Tesla", "OpenAI", "DeepSeek",
})


def _find_foreign_jargon(text: str) -> list[str]:
    """Find unfamiliar English words (len >= 4) that alienate mainstream 30-50yo Toutiao readers."""
    found: list[str] = []
    seen: set[str] = set()
    for tok in re.findall(r"\b[A-Za-z]{4,}\b", text or ""):
        if tok in ALLOWED_ENGLISH_TOKENS or tok.upper() in ALLOWED_ENGLISH_TOKENS:
            continue
        low = tok.lower()
        if low in ("http", "https", "html", "shtml", "true", "false"):
            continue
        if low not in seen:
            seen.add(low)
            found.append(tok)
    return found


def headline_shorthand(title: str) -> bool:
    """Catch compensation formulas and internal job abbreviations in final titles."""
    text = re.sub(r'[\s\u200b\ufeff]+', '', unicodedata.normalize('NFKC', title)).upper()
    return bool(re.search(r'采销|(?<![A-Z])(?:\d+(?:\.\d+)?N(?![A-Z0-9])|N\+\d+)', text))


def check_draft_quality(*, mode: str, track: str, title: str, body: str) -> list[str]:
    """Return a list of blocking quality/compliance issues; empty list means ready to publish."""
    issues: list[str] = []
    clean_title = (title or "").strip()
    clean_body = (body or "").strip()
    compact_body = re.sub(r"\s+", "", clean_body)

    # 1. Title checks
    if len(clean_title) < 8:
        issues.append(f"标题过短（仅 {len(clean_title)} 字），信息量不足")
    elif len(clean_title) > 28:
        issues.append(f"标题过长（{len(clean_title)} 字 > 28 字），手机端会被截断")
    for w in BANNED_TITLE_WORDS:
        if w in clean_title:
            issues.append(f"标题含低质禁用词「{w}」")
    for w in VAGUE_TITLE_SUBJECTS:
        if w in clean_title:
            issues.append(f"标题藏主语「{w}」：头条算法无法抽实体关键词，读者看不懂是谁，必须直呼具体名称或大众行业大词")
    for w in TITLE_JARGON_BLOCKLIST:
        if w in clean_title:
            issues.append(f"标题含财报/宏观黑话「{w}」：30-50岁普通人饭桌上不说这词，请翻成大白话动作（如进账/亏了/发不出工资/卖不掉）")
    if re.search(r'(?<![0-9])50岁|五十岁', re.sub(r'[\s\u200b\ufeff]+', '', unicodedata.normalize('NFKC',clean_title))):
        issues.append('标题不写读者年龄，改为具体处境')
    if headline_shorthand(clean_title):
        issues.append("标题含补偿公式或内部岗位简称，改用可核实的日常表述，保留条件和适用人群")
    title_foreign = _find_foreign_jargon(clean_title)
    if title_foreign:
        issues.append(f"标题含生僻英文洋名「{', '.join(title_foreign[:3])}」：必须改用中国读者看得懂的中文名或行业大词")
    body_foreign = _find_foreign_jargon(clean_body)
    if len(body_foreign) > 2:
        issues.append(f"正文生僻英文词过多（{len(body_foreign)}个：{', '.join(body_foreign[:4])}），请改说中文人话（有中文名必须写中文，如“币安”）")

    # 2. Body length & concrete-number density (anti-water)
    numbers = re.findall(r"\d+(?:\.\d+)?", clean_body)
    if mode == "long":
        if len(compact_body) < 1100:
            issues.append(f"长文正文偏单薄（仅 {len(compact_body)} 字 < 1100 字），缺少深度展开")
        if track == "stock" and len(numbers) < 4:
            issues.append(f"长文硬数据不足（仅 {len(numbers)} 处数字），疑似空心口水稿")
    else:
        if len(compact_body) < 200:
            issues.append(f"微头条过短（仅 {len(compact_body)} 字），干货不足")
        elif len(compact_body) > 680:
            issues.append(f"微头条偏啰嗦（{len(compact_body)} 字 > 680 字），请砍水分")
        if track == "stock" and len(numbers) < 2:
            issues.append(f"微头条缺少具体数字抓手（仅 {len(numbers)} 处数字）")
        first_para = re.split(r"\n\s*\n", clean_body, maxsplit=1)[0].strip()
        if len(re.sub(r"\s+", "", first_para)) > 140:
            issues.append(f"微头条首段过长（{len(first_para)} 字 > 140 字），超出折叠线黄金钩子区")
        if re.search(r"AI\s*资讯|【\s*(?:AI\s*快讯|AI\s*资讯|快讯)\s*】", clean_body, flags=re.IGNORECASE):
            issues.append("微头条含禁用词「AI资讯」或栏目头前缀")

    # 3. AI slop density check
    slop_hits = [p for p in AI_SLOP_PHRASES if p in clean_body]
    max_slop = 2 if mode == "long" else 1
    if len(slop_hits) > max_slop:
        issues.append(f"AI 机器腔/空洞套话过多（命中 {len(slop_hits)} 个：{', '.join(slop_hits[:4])}）")

    # 4. Compliance redlines (no stock buy/sell instructions)
    for bad in STOCK_ADVICE_REDLINES:
        if bad in clean_body or bad in clean_title:
            issues.append(f"触发合规红线：包含荐股/买卖指令词「{bad}」")

    return issues
