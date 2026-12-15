"""Apply only individually reviewed, pinned changes from trusted main, never discovery output."""
import datetime, hashlib, json, sys, socket, time
from urllib.error import HTTPError, URLError
from pathlib import Path
if not __debug__: raise RuntimeError("Optimized mode disables release checks")
from identity import scan
from evidence import MEDICAL,SUPPLIERS,host,download,check_snapshot,clinical_gate,us_gate,fragments

def digest(obj):
    return hashlib.sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def write(path,obj):
    Path(path).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')

def fetch_proof(url,allowed):
    try:
        return download(url,allowed)
    except HTTPError as err:
        if err.code not in (408,429,500,502,503,504): raise
        reason='HTTP '+str(err.code)
    except (TimeoutError,socket.gaierror,ConnectionError,URLError) as err:
        reason=type(err).__name__
    print('::notice::Retrying source once after '+reason)
    time.sleep(3)
    return download(url,allowed)

def verify(p, fetch, *, as_of=None):
    row=p['row']
    evidence=p['evidence']
    assert p['decision']=='approved' and p['reviewed_hash']==digest([row,evidence,p['base']])
    assert evidence['sha256']==digest(row) and evidence['status']==row['audit_status']
    today=datetime.date.today() if fetch or not as_of else datetime.date.fromisoformat(as_of)
    assert 0 <= (today-datetime.date.fromisoformat(evidence['date'])).days < 90
    assert set(evidence['proof'])==set(evidence['urls']) and evidence['proof']
    supported=set()
    for url,proof in evidence['proof'].items():
        allowed=MEDICAL if 'generic' in row else SUPPLIERS
        host(url,allowed)
        assert proof['excerpt'] and proof['fields']
        assert proof['kind'] and proof['fragments']==fragments(proof['values'])
        supported.update(proof['fields'])
        if fetch:
            assert check_snapshot(url,fetch_proof(url,allowed),proof), 'material evidence change'
    assert set(evidence['fields'])<=supported
    if 'submission' in evidence:
        from intake import gate
        gate(row,evidence)
        assert p['base']==evidence['submission']['base']
    if 'generic' in row:
        if 'submission' in evidence and row['audit_status']!='cn_scope':pass
        elif row['audit_status']=='us_scope':us_gate(row,evidence)
        else:clinical_gate(row,evidence)
        assert evidence['field_evidence'] and row['verified_on']==evidence['date']
        for field,detail in evidence['field_evidence'].items():
            assert detail['url'] in evidence['proof'] and detail['excerpt']
            assert detail['sha256']==evidence['proof'][detail['url']]['sha256']
    else:
        assert row['audit_status']=='spec' and row['verified_on']==evidence['date']
        for url,proof in evidence['proof'].items():
            if proof['kind']=='title':
                assert host(url)=='www.tp-link.com'
                model,spec,maker=map(str.strip,proof['values']['model_spec'].split('|'))
                assert maker=='TP-Link' and row['bar']==[maker+' '+model] and row['origin_traits']==spec
    assert row['source_url'] in evidence['urls']
    changed={k for k in row if k not in ['id','audit_status','verified_on','audit_scope','markers','source_url','second_url'] and row[k]}
    if 'submission' in evidence and evidence['before']:
        changed={k for k in changed if evidence['before'].get(k)!=row[k]}
    assert changed<=supported, changed-supported

def run():
    results=[]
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
            if p['base'] is None and k in rows and rows[k]!=row:
                results.append([k,'superseded'])
                continue
            if rows.get(k)==row:
                results.append([k,'unchanged'])
                continue

            try:
                assert ('generic' in row)==(page=='drug') and ('item' in row)==(page=='tools')
                assert (digest(rows[k]) if k in rows else None)==p['base']
                verify(p,True)
                proposed={**rows,k:row}
                if page=='drug':
                    conflicts=scan(proposed.values())
                    assert not any(k in ids for ids in conflicts.values()) or p.get('reviewed_conflicts')==digest(conflicts)
                else:
                    if 'submission' in p['evidence']:
                        assert not any(other['id']!=k and (other.get('source_url')==row['source_url'] or set(other['bar']) & set(row['bar'])) for other in rows.values())
                    assert len({r['item'].casefold() for r in proposed.values()})==len(proposed)
            except Exception as err:
                reason=type(err).__name__
                if isinstance(err,HTTPError):reason+=' '+str(err.code)
                if str(err)=='material evidence change':reason='evidence changed, review required'
                results.append([k,'skipped',reason])
                print('::warning::Skipped',file.name,reason)
                continue
            results.append([k,'updated' if k in rows else 'added'])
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

    write('release-result.json',results)

if __name__=='__main__':
    run()
