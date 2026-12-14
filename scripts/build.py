"""Validate canonical JSON and refresh the embedded, offline-readable catalogues."""
import json, hashlib, sys, re, collections, datetime, subprocess
from pathlib import Path
from evidence import host,fragments,clinical_gate
if not __debug__:raise RuntimeError("Checks require assertions")

def encode(x):
    return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))

def fingerprint(x):
    return hashlib.sha256(encode(x).encode()).hexdigest()

def write(path,s):
    p=Path(path)
    if '--check' in sys.argv:
        assert p.read_text()==s,path
    else:
        p.write_text(s)

def archive(path,x):
    write(path,json.dumps(x,ensure_ascii=False,indent=2)+'\n')

def validate(r):
    for field in ['source_url','second_url','category_url','pmda_url']:
        if field in r: host(r[field]); assert re.fullmatch(r'https://[^\s"<>]+',r[field])
    status=r['audit_status']
    assert status in ['pending','partial_pending','scope_verified','us_scope','spec','stale','conflict','cn_scope','verified']
    if status in ['scope_verified','us_scope','spec','verified']:
        assert r['source_url'] and datetime.date.fromisoformat(r['verified_on'])<=datetime.date.today()
        assert r.get('markers') or r.get('audit_scope')
    if status=='us_scope':
        x=r['us_record']
        assert x['RLD']=='Yes' and x['Trade_Name']==r['origin_brand_en'].upper()
        assert x['DF;Route'].split(';')[0] in r['forms']
        assert all(x[f].lower() in r['note'].lower() for f in ['Ingredient','Strength','Appl_No'])
    if 'item' in r:assert r['verdict'] in ['depends','import','domestic_ok'] and r['bar']
    else:assert r['forms'] and r['generic']
    assert isinstance(r['aliases'],list) and isinstance(r['domestic_examples'],list)

home=Path('index.html').read_text()
pending={}
for page,key,title in [('drug','drugs','generic'),('tools','items','item')]:
    d=json.load(open('data/'+page+'.json'))
    rows=d[key]
    assert d['meta']['count']==len(rows)
    for field in ['id',title]:
        assert len({r[field].strip().casefold() for r in rows if r[field].strip()})==len(rows),field
    if page=="drug":
        from identity import scan
        archive("audit/possible-duplicates.json",scan(rows))
    evidence=json.load(open('audit/'+page+'.json'))
    assert set(evidence)=={r['id'] for r in rows}
    for r in rows:
        if r.get('us_record'):
            assert r.get('us_rld') is True and r['category']!='美国参比制剂'
        if r.get('cn'):
            assert all(re.fullmatch(r'https://www[.]nhsa[.]gov[.]cn/attach/[^<> ]+[.]pdf',p['url']) for p in r['cn'])
        validate(r)
        e=evidence[r['id']]
        assert e['sha256']==fingerprint(r) and e['status']==r['audit_status'],r['id']
        for url,proof in e.get('proof',{}).items():
            host(url)
            if proof.get('kind'):
                assert proof['fragments']==fragments(proof['values']), r['id']
                if proof['kind']=='fda_ob':assert r['us_record']==proof['values']
        if isinstance(e.get('review'),dict) and e['review']['kind']=='filing_only':
            clinical_gate(r,e)
        if r.get("cn"):
            assert all(p["url"] in e["urls"] and p["name"] and p["holder"] for p in r["cn"])
            assert e["field_evidence"] and e["date"]
        if r['audit_status'] in ('verified','spec','us_scope'):
            assert e['summary'] and e['urls'] and e['fields'] and e['date']
    pending[page]=[r['id'] for r in rows if r['audit_status'] not in ('verified','spec','us_scope','scope_verified')]
    cats=collections.Counter(r['category'] for r in rows)
    assert all(cats) and sum(cats.values())==len(rows)
    print(page,len(rows),collections.Counter(r['audit_status'] for r in rows))
    path=page+'.html'
    html=Path(path).read_text()
    head,tail=html.split('application/json">')
    tail=tail.split('</script>',1)[1]
    html=head+'application/json">'+encode(d).replace('<','\\u003c')+'</script>'+tail
    subprocess.run(['node','--check'],input=html.split('<script>')[-1].split('</script>')[0],text=True,check=True)
    write(path,html)
    home=re.sub('(<a class="item" href="'+page+r'\.html">[\s\S]*?<span class="val"><b>)\d+',lambda m:m[1]+str(len(rows)),home)
    label='药品' if page=='drug' else '工具'
    home=re.sub(label+r' \d{4}-\d\d-\d\d',label+' '+d['meta']['updated'],home)
archive('audit/pending.json',pending)
write('index.html',home)
