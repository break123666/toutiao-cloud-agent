"""Pre-publish quality gate to catch AI slop, watery filler, and compliance violations BEFORE publishing."""

from __future__ import annotations

import re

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
