"""Apply only individually reviewed, pinned changes from trusted main, never discovery output."""
import datetime, hashlib, json, urllib.request, sys
from pathlib import Path
from urllib.parse import urlparse
from identity import scan

def digest(obj):
    return hashlib.sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def write(path,obj):
    Path(path).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')

def verify(p, fetch):
    row=p['row']
    evidence=p['evidence']
    assert p['decision']=='approved' and p['reviewed_hash']==digest([row,evidence,p['base']])
    assert evidence['sha256']==digest(row) and evidence['status']==row['audit_status']
    assert 0 <= (datetime.date.today()-datetime.date.fromisoformat(evidence['date'])).days < 90
    assert set(evidence['proof'])==set(evidence['urls']) and evidence['proof']
    supported=set()
    for url,proof in evidence['proof'].items():
        location=urlparse(url)
        assert location.scheme=='https' and location.netloc in {'www.nhsa.gov.cn','www.mi.com','www.fda.gov','www.ema.europa.eu','api.fda.gov','www.pmda.go.jp'}
        assert proof['excerpt'] and proof['fields']
        supported.update(proof['fields'])
        if fetch:
            with urllib.request.urlopen(url,timeout=35) as response:
                assert response.url==url
                assert hashlib.sha256(response.read(20000000)).hexdigest()==proof['sha256']
    assert set(evidence['fields'])<=supported
    if 'generic' in row:
        assert row['audit_status'] in ('cn_scope','us_scope','scope_verified')
        assert evidence['field_evidence'] and row['verified_on']==evidence['date']
        for field,detail in evidence['field_evidence'].items():
            assert detail['url'] in evidence['proof'] and detail['excerpt']
            assert detail['sha256']==evidence['proof'][detail['url']]['sha256']
    assert row['source_url'] in evidence['urls']
    changed={k for k in row if k not in ['id','audit_status','verified_on','audit_scope','markers','source_url','second_url'] and row[k]}
    assert changed<=supported, changed-supported

def run():
    for page,key in [('drug','drugs'),('tools','items')]:
        path='data/'+page+'.json'
        log='audit/'+page+'.json'
        data=json.load(open(path))
        audit=json.load(open(log))
        rows={r['id']:r for r in data[key]}
        changes=[]
        for file in sorted(Path('audit/approved',page).glob('*.json')):
            p=json.load(open(file))
            row=p['row']
            k=row['id']
            if rows.get(k)==row:continue
            if any(old.get('id')==k for old in rows.values()) and p['base'] is None:continue
            try:
                assert (digest(rows[k]) if k in rows else None)==p['base']
                verify(p,True)
                proposed={**rows,k:row}
                if page=='drug':
                    conflicts=scan(proposed.values())
                    assert not any(k in ids for ids in conflicts.values()) or p.get('reviewed_conflicts')==digest(conflicts)
                else:
                    assert len({r['item'].casefold() for r in proposed.values()})==len(proposed)
            except Exception as err:
                print('Skipped',file,type(err).__name__)
                continue
            rows=proposed
            audit[k]=p['evidence']
            changes.append(k)
        if changes:
            data[key]=list(rows.values())
            data['meta'].update(count=len(rows),updated=str(datetime.date.today()))
            write(path,data)
            write(log,audit)
            with open('CHANGELOG.md','a') as f:
                print('\n##',datetime.date.today(),page,'通过预审及来源指纹复查',', '.join(changes),file=f)
            print('Released',changes)

if __name__=='__main__':
    run()
