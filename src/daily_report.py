"""Aggregate public counts only. Never publish draft or follower details."""
from datetime import datetime,timedelta
from .dedup import BJT, count_day_entries, load_ledger
from .config import LEDGER_PATH, METRICS_DIR
from .desk_review import review

def main():
    now = datetime.now(BJT)
    day = now.date().isoformat()
    total, longs, flashes = count_day_entries(load_ledger(LEDGER_PATH),day)
    data = review(METRICS_DIR)
    print(f"# 北京时间 {now:%Y-%m-%d %H:%M} · 交稿与同龄观察")
    print(f"今日本号交稿 {total}，长文 {longs}/4，微头条 {flashes}/4。实际发布按平台对账。")
    print(f"台账已知今日发布 {data['按已知发布日期'].get(day,0)}。全部已标发布 {data['标记发布']}，其中精确双时间 {data['精确发布及采集时间']}，重复作品ID {data['重复作品ID数_待排查']}。")
    for hours in (24,72):
        print(f"\n## 满 {hours} 小时（两小时内首条，近七天发布）")
        groups = [g for g in data[str(hours)+'小时_按北京发布日期与体裁']
                  if (now.date()-timedelta(days=7)).isoformat() <= g['日期'] <= day]
        if not groups:
            print("暂无可比读数。缺数据不能判定表现。")
        for g in groups:
            items = sorted(g['作品'],key=lambda r:int(r['reads'].replace(',','')),reverse=True)
            pairs = '，'.join('#'+r['issue_number']+' 阅读 '+str(int(r['reads'].replace(',',''))) for r in items if (r.get('issue_number') or '').isdigit())
            print(f"- {g['日期']} {'长文' if g['体裁']=='long' else '微头条'} · {len(items)} 篇，中位 {g['汇总']['阅读中位数']}。{pairs}")
    print("\n涨粉与封面在 Muse 私有记录中核对。阅读不代表净增。")
    if day < "2026-12-27":
        print("切换日旧批次已超新上限，今日停发。")
    if (day >= "2026-12-27" and (longs>4 or flashes>4 or total>8)) or data['重复作品ID数_待排查']:
        raise SystemExit("Quota or ID mismatch. Reconcile before further publication.")

if __name__=='__main__':
    main()
