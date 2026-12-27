"""One scheduled editorial slot. Manual actions are always read-only trials."""
from __future__ import annotations
import json,os,re,subprocess,sys,time
from datetime import datetime
from pathlib import Path
from . import desk
from .config import LEDGER_PATH,ROOT_DIR,POSTS_DIR,GitHubConfig
from .cloud_review import call,DEEP,DEEP_ALT,GOOGLE,approve,FIELDS,RUBRIC
from .dedup import (BJT,load_ledger,recent_entries,count_day_entries,is_slot_done,
                     is_similar_topic,save_ledger,record_entry,append_archive_entry,sync_metrics_row,post_day_dir)
from .quality_gate import check_draft_quality
from .github_publisher import create_github_issue,format_post_markdown

WINDOWS={s[0]:s[1:] for s in desk.SLOTS}
CRONS={
    '23 23 * * *':'0720','55 23 * * *':'0750','30 0 * * *':'0825','7 1 * * *':'0900','35 1 * * *':'0930',
    '5 2 * * *':'1000','35 2 * * *':'1030','5 3 * * *':'1100','35 3 * * *':'1130','7 4 * * *':'1200',
    '35 4 * * *':'1230','5 5 * * *':'1300','35 5 * * *':'1330','5 6 * * *':'1400','35 6 * * *':'1430',
    '5 7 * * *':'1500','35 7 * * *':'1530','5 8 * * *':'1600','35 8 * * *':'1630','7 9 * * *':'1700',
    '30 9 * * *':'1725','57 9 * * *':'1752','23 10 * * *':'1820','55 10 * * *':'1850','25 11 * * *':'1920',
    '55 11 * * *':'1950','25 12 * * *':'2020','55 12 * * *':'2050','25 13 * * *':'2120','55 13 * * *':'2150',
}

def slot_key(day,t):
    return f'{day}:{WINDOWS[t][0]}:desk{t}'

def allowed(now,t,ledger):
    day=now.date().isoformat()
    if t not in WINDOWS or day<desk.START or t not in desk.plan(now)[1]:return False
    total,longs,shorts=count_day_entries(ledger,day)
    mode_cap=20 if WINDOWS[t][0]=='long' else 10
    mode_cnt=longs if WINDOWS[t][0]=='long' else shorts
    return total<30 and mode_cnt<mode_cap and not is_slot_done(ledger,slot_key(day,t))

def safe_input(items):
    return {
        k:{a:v for a,v in obj.items() if a in ('text','title','date','source','related','pool','value_score','heat_level','rank_score','heat','value_evidence')}
        for k,obj in items.items()
    }

def compact(s):
    return re.sub(r'\s+','',s)

def check(raw,items,t,avoid):
    mode,direction,batch=WINDOWS[t]
    if raw.get('skip') is True:return None,'no suitable angle'
    key=str(raw.get('id',''))
    if key not in items:return None,'unknown source'
    proof=raw.get('evidence')
    if not isinstance(proof,str) or not 8<=len(compact(proof))<=55 or compact(proof) not in compact(items[key]['text']):
        return None,'missing source evidence'
    row=dict(raw,slot=t)
    valid=desk.valid({'drafts':[row]},items,batch,list(avoid))
    if t not in valid:
        title,body=row.get('title') or '',row.get('body') or ''
        flags=check_draft_quality(mode=mode,track='hot',title=title,body=body)
        return None,'local review: '+(' / '.join(flags[:2]) or 'metadata, overlap, repetition or inadequate evidence')
    draft=valid[t]
    text=compact(items[key]['text'])
    body=compact(draft['body'])
    if any(body[k:k+60] in text for k in range(0,len(body)-59,5)):
        return None,'extended copying'
    if any(re.search(r'^[=+@-]|[\r\n]|[<>]',draft[k]) for k in ('title','angle','structure')):
        return None,'unsafe metadata'
    return draft,'ready'

def produce(now,t,ledger,trial=False):
    mode,direction,batch=WINDOWS[t]
    day=now.date().isoformat()
    items={k:v for k,v in desk.sources(ledger).items() if len(v['text']) >= (700 if mode=='long' else 230)}
    print('Source candidates:',len(items),flush=True)
    if not items:return None,'no evidence'
    avoid=[e.get('title','') for e in recent_entries(ledger,days=7)]
    today_dirs=[e.get('actual_direction') or e.get('direction','') for e in ledger.get('entries',[]) if str(e.get('created_at','')).startswith(day) and (e.get('actual_direction') or e.get('direction'))]
    planned_pool='alpha' if t in desk.alpha_slots_for_day(day) else 'beta'
    if planned_pool=='alpha':
        alpha_only={k:v for k,v in items.items() if v.get('pool')=='alpha'}
        pool_items=alpha_only or {k:v for k,v in items.items() if v.get('pool')=='watch'}
        if not pool_items:return None,'no alpha candidates'
    else:
        beta_only={k:v for k,v in items.items() if v.get('pool')=='beta'}
        pool_items=beta_only or items
    slot_pool=(
        'Alpha探索仓位（仅从本轮隔离后的高价值探索候选中挑选；无合格题允许 skip 空仓）'
        if planned_pool=='alpha'
        else 'Beta主力仓位（优先挑 pool=beta 且已验证需求等级 heat_level 为 H2/H1、value_score>=20 的高确定性题；若本轮无 beta 则从高分探索题择优或 skip）'
    )
    brief=dict(北京时间=now.isoformat(timespec='minutes'),
         本次仓位=slot_pool,
         优先方向倾向=f'{direction}（软倾向非硬锁：若其他方向出现更高分硬事件且今日未扎堆，可跨方向抢先写，并在 actual_direction 如实写明实际方向）',
         今日已写方向=today_dirs,
         体裁='长文1200–1500字，正文不含空白至少1100字' if mode=='long' else '微头条260–420字，第一段少于100字',
         标题要求='主标题和备选均16–22字，不超过28个字符',近稿勿重复=avoid[-24:],
         同龄观察_小时编号体裁实发标题展现阅读点击率角度=desk.recent_stats(day)[-12:],
         编辑复测建议=desk.review_notes(day),资料=safe_input(pool_items))
    system=(ROOT_DIR/'prompts/cloud_writer.md').read_text()
    model=DEEP
    try:
        raw=call(model,system,brief,16384 if mode=='long' else 8192)
    except RuntimeError as e:
        if not any(x in str(e) for x in ('429','HTTP 50','unavailable')):raise
        print('Primary temporarily unavailable. One approved alternative only.',flush=True)
        time.sleep(28)
        model=DEEP_ALT
        raw=call(model,system,brief,16384 if mode=='long' else 8192)
    print('Writer:',model,flush=True)
    draft,reason=check(raw,pool_items,t,avoid)
    if not draft:return None,reason
    source=safe_input(pool_items)[str(raw['id'])]
    review_in=dict(方向=direction,体裁=mode,原文={k:source[k] for k in ('title','text','source','date')},
                   同题同行标题_供PK=source.get('related',[]),
                   待审稿=dict(标题=draft['title'],备选标题=draft.get('alts',[]),正文=draft['body']))
    verdict=call(GOOGLE,RUBRIC,review_in,3000)
    failed=[k for k in FIELDS if verdict.get(k) is not True]
    print('Independent reviewer:',GOOGLE,'issues:',failed,flush=True)
    if not approve(verdict):return None,'rejected: '+','.join(failed)
    chosen=pool_items[str(raw['id'])]
    draft['model']=model
    draft['planned_pool']=planned_pool
    draft['actual_pool']=chosen.get('pool','watch')
    draft['planned_direction']=direction
    act_dir=str(raw.get('actual_direction') or '').strip()
    draft['actual_direction']=act_dir if (act_dir and len(act_dir)<=20 and '\n' not in act_dir) else direction
    draft['value_score']=chosen.get('value_score',0)
    draft['heat_level']=chosen.get('heat_level','NA')
    return draft,'accepted'

def deliver(now,t,draft):
    # Only a fresh scheduled event can post. Never execute a retry or a manual test as a release.
    if (os.getenv('GITHUB_EVENT_NAME')!='schedule' or os.getenv('GITHUB_REF')!='refs/heads/main'
            or os.getenv('GITHUB_RUN_ATTEMPT')!='1' or CRONS.get(os.getenv('TIME_SLOT'))!=t):
        raise RuntimeError('Not a live editorial window')
    subprocess.run(['git','pull','--ff-only','origin','main'],cwd=ROOT_DIR,check=True)
    ledger=load_ledger(LEDGER_PATH)
    current=datetime.now(BJT)
    if now.date()!=current.date() or not allowed(current,t,ledger):return False
    if any(draft['url'] in e.get('source_urls',[]) or is_similar_topic(draft['title'],e.get('title',''))
           for e in recent_entries(ledger,days=7)):return False
    day=now.date().isoformat()
    slot=slot_key(day,t)
    mode,direction,_=WINDOWS[t]
    kind='头条长文' if mode=='long' else '热点微头条'
    author='cloud/modelscope:'+draft['model']
    # Only the exact reviewed title and body are released.
    post=format_post_markdown(badge=kind,title=draft['title'],alt_titles=[],body_markdown=draft['body'],
                              source_urls=[draft['url']],provider_label=author,slot_id=slot)
    post=post.split('### 发头条前自查清单')[0].rstrip()+'\n'
    folder=post_day_dir(POSTS_DIR,day)/('articles' if mode=='long' else 'flash')
    folder.mkdir(exist_ok=True,parents=True)
    path=folder/f'{t}-desk.md'
    if path.exists():return False
    path.write_text(post)
    cfg=GitHubConfig(os.environ['GITHUB_TOKEN'],os.environ['GITHUB_REPOSITORY'])
    url=create_github_issue(cfg,issue_title=f"[{kind}] {draft['title']}",issue_body=post,
                           labels=[kind,'模型:DeepSeek'],repo_dir=ROOT_DIR)
    if not url:raise RuntimeError('Missing Issue, do not publish')
    actual_pool=draft.get('actual_pool','beta')
    planned_pool=draft.get('planned_pool','beta')
    planned_dir=draft.get('planned_direction',direction)
    actual_dir=draft.get('actual_direction',direction)
    record_entry(ledger,slot_id=slot,author=author,mode=mode,track='hot',topic=draft['topic'],
                 title=draft['title'],source_urls=[draft['url']],output_file=str(path.relative_to(ROOT_DIR)),
                 emailed=False,strategy_bucket=f"curated_{actual_pool}")
    entry=ledger['entries'][-1]
    entry.update(issue_url=url,angle=draft['angle'],direction=direction,
                 planned_direction=planned_dir,actual_direction=actual_dir,
                 planned_pool=planned_pool,actual_pool=actual_pool,
                 structure_type=draft['structure'],reviewer=GOOGLE,
                 value_score=draft.get('value_score',0),heat_level=draft.get('heat_level','NA'))
    save_ledger(LEDGER_PATH,ledger)
    append_archive_entry(entry)
    sync_metrics_row(entry)
    return True

def main():
    now=datetime.now(BJT)
    ledger=load_ledger(LEDGER_PATH)
    trial=os.getenv('GITHUB_EVENT_NAME')!='schedule'
    t=os.getenv('TEST_SLOT','1820') if trial else CRONS.get(os.getenv('TIME_SLOT'))
    if t not in WINDOWS or (not trial and (not allowed(now,t,ledger) or os.getenv('GITHUB_RUN_ATTEMPT')!='1')):
        print('Outside slot, already filled, or daily cap reached.');return
    print('Trial' if trial else 'Live',t,WINDOWS[t][1],flush=True)
    draft,status=produce(now,t,ledger,trial)
    print('Decision:',status)
    if not draft or trial:return
    print('Registered:',deliver(now,t,draft))

if __name__=='__main__':
    main()
