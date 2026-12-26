"""Exploratory rotation only. Different stories are not a randomized split test."""
from datetime import date
from statistics import median
import re

def assignment(day, slot):
    offset = (date.fromisoformat(day) - date(2026,12,27)).days
    if slot not in ('0900','2000') or not 0 <= offset < 7:
        return ''
    return ('金额','无金额')[(offset + int(slot=='2000')) % 2]

def guidance(day, slot):
    arm = assignment(day, slot)
    if not arm:
        return ''
    return ('先独立选好事件。若有明确金额和出人意料的企业动作，拟两个都突出同一动作的标题，'
            '只改变是否点明金额。主标题优先' + ('写明金额' if arm=='金额' else '不写金额') +
            '，另一个放备选。开头讲清谁在什么条件下做什么。不得混淆负债与欠款、承诺与完成。'
            '材料不适合或影响质量就按原规则选最佳标题，禁止凑数字。')

def arm(title):
    # Narrow, auditable definition. Ambiguous units do not count as confirmed currency.
    if re.search(r'\d[\d,.，]*\s*[万亿千百]*\s*(?:美元|港元|亿元|元|块钱)',title):
        return '金额'
    if re.search(r'[万亿]|元|块|美元|￥|¥|\$',title):
        return ''
    return '无金额'

def verified_pair(day, slot, draft):
    expected = assignment(day, slot)
    if expected and arm(draft['title'])==expected and any(
            arm(t) and arm(t)!=expected for t in draft.get('alts',[])):
        return '金额轮换-'+expected
    return 'curated'

def describe(items):
    lines=[]
    for label in ('金额','无金额'):
        group=[r for r in items if r.get('strategy_bucket')=='金额轮换-'+label
               and r.get('title') and r['title']==r.get('published_title')
               and arm(r['title'])==label and int(r['impressions'].replace(',',''))>0]
        if not group:
            continue
        ratios=[1000*int(r['reads'].replace(',',''))/int(r['impressions'].replace(',','')) for r in group]
        lines.append(f'{label}组 {len(group)} 篇，每千展现阅读中位数 {median(ratios):.1f}')
    if lines:
        return '企业长文标题探索（仅实发标题一致） · '+'，'.join(lines)+'。不同事件，仅供观察，不能归因或推断涨粉。'
    return ''
