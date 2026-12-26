"""Read local monthly + optional observation CSVs, never post or mutate the source."""
import argparse, csv, json
from pathlib import Path
from collections import Counter, defaultdict
from statistics import median
from datetime import datetime, timedelta, timezone
BJT = timezone(timedelta(hours=8))

def num(r, k):
    s = (r.get(k) or '').strip().replace(',','')
    return int(s) if s.isdecimal() else None

def dt(s):
    try:
        d = datetime.fromisoformat(s.replace('Z','+00:00'))
        return d.astimezone(BJT) if d.tzinfo else None
    except (ValueError, TypeError, AttributeError):
        return None

def load(p):
    with p.open(encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            yield {k:(v or '').strip() for k,v in row.items() if k}

def stats(group):
    ok = [r for r in group if all(num(r,k)!=None for k in ['reads','impressions'])]
    reads = [num(r,'reads') for r in ok]
    attributed = [r for r in ok if num(r,'new_followers')!=None]
    n = sum(num(r,'new_followers') for r in attributed)
    denom = sum(num(r,'reads') for r in attributed)
    return dict(篇数=len(group),有展现及阅读=len(ok),总阅读=sum(reads) if reads else None,
                阅读中位数=median(reads) if reads else None,零阅读=reads.count(0),
                阅读不超五=sum(i<=5 for i in reads),
                移除最高后总阅读=sum(reads)-max(reads) if len(reads)>1 else None,
                可归因篇数=len(attributed),作品涨粉合计=n if attributed else None,
                每千阅读涨粉=round(n*1000/denom,2) if denom else None)

def pending(row):
    status = row.get('published_to_toutiao', '').lower()
    note = row.get('review_notes', '')
    return (status in {'pending', 'reviewing', '审核中', '待审核'} or
            note.startswith(('审核中', '待审核', '待审：', '待审 ')))

def review(root, day=None):
    files = sorted(root.glob('????-??.csv'))
    if not files:
        raise SystemExit('未找到月表')
    rows = [r for f in files for r in load(f)]
    waiting = [r for r in rows if pending(r)]
    pub = [r for r in rows if r.get('published_to_toutiao','').lower()=='yes' and not pending(r)]
    obs = [r for f in sorted((root/'observations').glob('*.csv')) for r in load(f)]
    ids = Counter(r.get('toutiao_content_id') for r in pub if r.get('toutiao_content_id'))
    clean = [r for r in pub if not r.get('toutiao_content_id') or ids[r['toutiao_content_id']]==1]
    history=defaultdict(list)
    for r in obs:
        if r.get('toutiao_content_id'):
            history[r['toutiao_content_id']].append(r)
    ready_ids = {r['toutiao_content_id'] for r in clean
                 if r.get('toutiao_content_id') and dt(r.get('published_at'))}
    fields = 'published_title toutiao_content_id structure_type cover_type'.split()
    out=dict(月表行=len(rows),标记发布=len(pub),待核审核状态=len(waiting),
             缺发布状态=sum(not r.get('published_to_toutiao') and not pending(r) for r in rows),
             观测作品数=len(history),未匹配观测作品数=len(history.keys()-ids.keys()),
             已匹配但时间或ID待核=len((history.keys() & ids.keys())-ready_ids),
             缺作品ID=sum(not r.get('toutiao_content_id') for r in pub),
             重复作品ID数_待排查=sum(q>1 for q in ids.values()),发布行非空={k:sum(bool(r.get(k)) for r in pub) for k in fields},
             精确发布及采集时间=sum(bool(dt(r.get('published_at')) and dt(r.get('measured_at'))) for r in pub),
             按已知发布日期=dict(Counter(r.get('published_at','')[:10] or '未知' for r in pub)),
             当前混合快照_不用于排名={k:stats([r for r in clean if k=='全部' or r.get('mode')==k]) for k in ['全部','long','flash']})
    for hours in (24,72):
        groups = defaultdict(list)
        for r in clean:
            p=dt(r.get('published_at'))
            cid=r.get('toutiao_content_id')
            if not p or not cid or (day and p.date().isoformat()!=day):
                continue
            eligible=[]
            for a in [r]+history[cid]:
                t=dt(a.get('measured_at'))
                if t and timedelta(hours=hours)<=t-p<timedelta(hours=hours+2) and all(num(a,k)!=None for k in ['impressions','reads']):
                    eligible.append((t,a))
            if eligible:
                t,a=min(eligible,key=lambda x:x[0])
                z={k:r.get(k) for k in ['strategy_bucket','title','mode','issue_number','published_at','direction','angle','structure_type','cover_type','published_title']}
                z.update({k:a.get(k) or None for k in 'impressions reads ctr new_followers completion_rate comments measured_at'.split()})
                groups[(p.date().isoformat(),r.get('mode') or '未知')].append(z)
        out[str(hours)+'小时_按北京发布日期与体裁']=[dict(日期=d,体裁=m,汇总=stats(g),作品=g) for (d,m),g in sorted(groups.items())]
    return out

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--repo',type=Path,default=Path.home()/'.gemini/antigravity/scratch/toutiao-cloud-agent')
    ap.add_argument('--day',help='YYYY-MM-DD 北京发布日期，仅筛选24/72小时分组')
    args=ap.parse_args()
    print(json.dumps(review(args.repo/'data/metrics',args.day),ensure_ascii=False,indent=2))
