"""Aggregate public counts only. Never publish draft or follower details."""
from datetime import datetime,timedelta
from collections import defaultdict
from .dedup import BJT, count_day_entries, load_ledger
from .config import LEDGER_PATH, METRICS_DIR
from .title_trial import describe
from .desk_review import review, stats

def main():
    now = datetime.now(BJT)
    day = now.date().isoformat()
    total, longs, flashes = count_day_entries(load_ledger(LEDGER_PATH),day)
    data = review(METRICS_DIR)
    print(f"# 北京时间 {now:%Y-%m-%d %H:%M} · 交稿与同龄观察")
    print(f"今日仓库交稿 {total}，长文 {longs}，微头条 {flashes}。实际提交数含其他渠道和待审作品，以平台为准。")
    print(f"台账已知今日发布 {data['按已知发布日期'].get(day,0)}。全部已标发布 {data['标记发布']}，其中发布与采集时间齐全 {data['精确发布及采集时间']}，重复作品ID {data['重复作品ID数_待排查']}。")
    print(f"全库待确认审核结果 {data['待核审核状态']}，不列入已发和效果比较。已发记录缺作品 ID {data['缺作品ID']}。")
    print(f"增量观测共 {data['观测作品数']} 个作品，未匹配已发作品 {data['未匹配观测作品数']}，已匹配但时间或 ID 待核 {data['已匹配但时间或ID待核']}。")
    if data['未匹配观测作品数'] or data['已匹配但时间或ID待核']:
        print("先按头条后台核对作品 ID、实发标题、带时区的发布时间。禁止按读数或记录顺序推断。")
    for hours in (24,72):
        print(f"\n## 满 {hours} 小时（两小时内首条，近七天发布）")
        groups = [g for g in data[str(hours)+'小时_按北京发布日期与体裁']
                  if (now.date()-timedelta(days=6)).isoformat() <= g['日期'] <= day]
        if not groups:
            print("暂无可比读数。缺数据不能判定表现。")
        by_mode = defaultdict(list)
        for g in groups:
            by_mode[g['体裁']].extend(g['作品'])
        for mode, items in sorted(by_mode.items()):
            summary = stats(items)
            rest = summary['移除最高后总阅读']
            label = {'long':'长文', 'flash':'微头条'}.get(mode, '体裁待核')
            print(f"- {label}近七天共 {len(items)} 篇，阅读中位数 {summary['阅读中位数']}，移除最高一篇后总阅读 {rest if rest is not None else '样本不足'}。")
        trial = describe(by_mode.get("long",[]))
        if trial:
            print(trial)
        for g in groups:
            items = sorted(g['作品'],key=lambda r:int(r['reads'].replace(',','')),reverse=True)
            pairs = '，'.join('#'+r['issue_number']+' 阅读 '+str(int(r['reads'].replace(',',''))) for r in items if (r.get('issue_number') or '').isdigit())
            print(f"- {g['日期']} {'长文' if g['体裁']=='long' else '微头条'} · {len(items)} 篇，中位 {g['汇总']['阅读中位数']}。{pairs}")
    print("\n涨粉与封面在 Muse 私有记录中核对。阅读不代表净增。")
    if day < "2026-12-27":
        print("切换日旧批次已超新上限，自动发布已停。")
    if (day >= "2026-12-27" and (longs>4 or flashes>4 or total>8)) or data['重复作品ID数_待排查']:
        raise SystemExit("Quota or ID mismatch. Reconcile before further publication.")

if __name__=='__main__':
    main()
