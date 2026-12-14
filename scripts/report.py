"""Compare real remote revisions, even on a skipped or failed release."""
import json, os, subprocess
from pathlib import Path
from collections import Counter

def git(*args):
    return subprocess.check_output(['git',*args],text=True).strip()

def output():
    base=os.environ.get('BASE_SHA') or git('rev-parse','HEAD^')
    tip=os.environ.get('TIP_SHA') or git('rev-parse','HEAD')
    print('## 数据库变更记录')
    print('比较',base,'→',tip,'。工作流状态：',os.getenv('RESULT','本地复核'))
    for page,key,name in [('drug','drugs','generic'),('tools','items','item')]:
        def rows(sha):
            return {r['id']:r for r in json.loads(git('show',sha+':data/'+page+'.json'))[key]}
        old,new=rows(base),rows(tip)
        added=new.keys()-old.keys()
        removed=old.keys()-new.keys()
        changed=[k for k,r in new.items() if k in old and old[k]!=r]
        print('\n###',page,len(old),'→',len(new),'净增',len(new)-len(old))
        print('新增',len(added),'，修改',len(changed),'，删除或合并',len(removed))
        for label,ids,db in [('新增',added,new),('修订',changed,new),('移除',removed,old)]:
            if ids:print('\n'+label+' · '+'、'.join(db[k][name] for k in sorted(ids)))
        x,y=[Counter(r['category'] for r in items.values()) for items in (old,new)]
        print('\n分类 · '+'、'.join(f'{k} {x[k]} → {y[k]}' for k in sorted(x.keys()|y.keys()) if x[k]!=y[k]))
        status=Counter(r['audit_status'] for r in new.values())
        print('\n全库状态（非本轮新增核验数）',dict(status),'完整核验',status['verified'])
        print('\n证据更新以 audit/'+page+'.json 中原文及范围为准，访问成功不能确认事实。')
    for filename in ['source-check.json','release-result.json']:
        if not Path(filename).exists():continue
        report=json.loads(Path(filename).read_text())
        if filename=='source-check.json':
            print('\n候选名称（未核验）',len(report['drug_candidates']),len(report['tool_candidates']),
                  '访问失败',len(report['unavailable']),'证据变化或不可读',len(report['changed_evidence']))
        else:
            print('\n预审处理（非上线结果）',dict(Counter(r[1] for r in report)))
            for row in report:
                if row[1]=='skipped':print('\n未发布',row[0],row[2])
    print('\n页面状态',os.environ.get('ONLINE','另查部署运行与线上比对结果'))

if __name__=='__main__':output()
