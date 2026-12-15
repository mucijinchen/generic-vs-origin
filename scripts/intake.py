"""Compile reviewed submissions only. No caller-supplied HTML, commands or generated clinical advice."""
import datetime, html, json, re, subprocess, sys, os
from pathlib import Path
from evidence import require, host, MEDICAL, SUPPLIERS, sha, fragments
from release import digest, verify, write, fetch_proof

EMA='https://www.ema.europa.eu/en/'
PIM='https://pim.mitutoyo.com/products/small-tool-instruments-and-data-management/calipers/digimatic-calipers/absolute-digimatic-caliper/'
TOOLS={'mi_spec','mitutoyo_row'}
KINDS={'mi_spec','ema_smpc','ema_biosimilar','mitutoyo_row','nhsa_application'}
def plain(s):
    return ' '.join(html.unescape(re.sub('<[^>]+>',' ',s)).split())

def extract_review(url,body,spec):
    kind=spec['kind']
    if kind=='mitutoyo_row':
        require(url==PIM,'wrong product series')
        rows=re.findall(r'<tr\b[^>]*>(.*?)</tr>',body.decode(),re.S|re.I)
        found=[]
        header=[]
        for row in rows:
            if '<th' in row:
                header=[plain(v) for v in re.findall(r'<th\b[^>]*>(.*?)</th>',row,re.S)]
            cells=[plain(v) for v in re.findall(r'<td\b[^>]*>(.*?)</td>',row,re.S)]
            if cells and cells[0]==spec['model']:
                require(header[:1]==['Order No.:'] and header[4:8]==['Range:','Resolution:','Accuracy:','Repeatability:'] and len(cells)==len(header),'table layout changed')
                found.append(dict(model=cells[0],**{h[:-1]:v.split(' / ')[0] for h,v in zip(header[4:8],cells[4:8])}))
        require(len(found)==1,'ambiguous model')
        return found[0]
    if kind=='ema_biosimilar':
        s=plain(body.decode())
        require(url==EMA+'medicines/human/EPAR/'+spec['brand'].lower(),'wrong EPAR')
        phrase=spec['brand']+' contains the active substance '
        require(s.count(phrase)==1,'ambiguous EPAR')
        quote=phrase+s.split(phrase)[1].split('For more information')[0].strip()
        m=re.fullmatch(re.escape(phrase)+r"([a-z]+) and is a ‘biosimilar medicine’. This means that "+re.escape(spec['brand'])+r" is highly similar to a biological medicine \(also known as the ‘reference medicine’\) that is already authorised in the European Union \(EU\)\. The reference medicine for "+re.escape(spec['brand'])+r" is ([A-Za-z]+)\.",quote)
        require(m,'biosimilar relationship changed')
        return dict(ingredient=m[1],reference=m[2],brand=spec['brand'],relationship=quote)
    require(kind=='ema_smpc' and body.startswith(b'%PDF-'),'expected SmPC PDF')
    require(url==EMA+'documents/product-information/'+spec['brand'].lower()+'-epar-product-information_en.pdf','wrong product PDF')
    raw=subprocess.run(['pdftotext','-layout','-','-'],input=body,timeout=35,capture_output=True,check=True).stdout.decode()
    blocks=re.split(r'1\.\s+NAME OF THE MEDICINAL PRODUCT\s+',raw.split('ANNEX II')[0])[1:]
    out={'brand':spec['brand'],'ingredient':spec['ingredient']}
    for i,entry in enumerate(spec['presentations']):
        name,composition,route=entry
        valid=[b for b in blocks if name in [line.strip() for line in b.split('2.')[0].splitlines()]]
        require(len(valid)==1 and name.split()[0].casefold()==spec['brand'].casefold(),'wrong presentation')
        block=valid[0]
        text=' '.join(block.split())
        require(composition in text.split('2. QUALITATIVE AND QUANTITATIVE COMPOSITION')[1].split('3. PHARMACEUTICAL FORM')[0] and ' '+spec['ingredient'] in composition,'wrong ingredient')
        require(route in text.split('4.2 Posology and method of administration')[1].split('4.3 Contraindications')[0],'route not in section 4.2')
        holder=re.search(r'7\.\s+MARKETING AUTHORISATION HOLDER\s*\n([^\n]+)',block)[1].strip()
        require(holder==out.setdefault('holder',holder),'inconsistent holder')
        if spec['indication'] in text.split('4.1 Therapeutic indications')[1].split('4.2 Posology')[0]:
            out['indication']=spec['indication']
        out['presentation_'+str(i)]=[name,composition,route]
    require('indication' in out,'clinical classification not supported')
    return out

def url_for(s):
    if s['kind']=='mi_spec':
        require(re.fullmatch('xiaomi-[a-z0-9-]+',s['slug']),'bad model URL')
        require(1<=len(s['labels'])<=6 and len(set(s['labels']))==len(s['labels']),'ambiguous spec')
        return 'https://www.mi.com/global/product/'+s['slug']+'/specs/'
    if s['kind']=='mitutoyo_row':return PIM
    if s['kind']=='nhsa_application':
        code=s['code']
        require(re.fullmatch('YPS[WN]2026[0-9]{5}',code),'bad code')
        return 'https://www.nhsa.gov.cn/attach/Ypsn2026/'+code+'/'+code+'.pdf'
    require(re.fullmatch('[A-Za-z]+',s['brand']),'bad brand')
    slug=s['brand'].lower()
    if s['kind']=='ema_smpc':return EMA+'documents/product-information/'+slug+'-epar-product-information_en.pdf'
    return EMA+'medicines/human/EPAR/'+slug

def render(s,v,old,day):
    k=s['id'];kind=s['kind'];url=url_for(s)
    require(s['decision']=='reviewed' and kind in KINDS,'not reviewed')
    require((digest(old) if old else None)==s['base'],'stale baseline')
    require(re.fullmatch('[a-z0-9_]{2,80}',k),'invalid id')
    require(0<=(datetime.date.fromisoformat(day)-datetime.date.fromisoformat(s['date'])).days<90,'expired review')
    row=dict(id=k,source_url=url,verified_on=day,aliases=[],domestic_examples=[],origin_company='')
    if kind=='mi_spec':
        require(v==s['expected'] and v['product'].startswith('Xiaomi ') and 'product' not in s['labels'],'model or spec mismatch')
        require(all(v[label].strip() for label in s['labels']),'missing value')
        catalog=json.loads(Path('data/tools.json').read_text())['items']
        require(s['category'] in {r['category'] for r in catalog} and s['item'].strip(),'unknown category')
        if old:
            require(old['audit_status']=='pending' and (s['item'],s['category'])==(old['item'],old['category']),'wrong target')
        require(not any(r['id']!=k and (r.get('source_url')==url or v['product'] in r['bar']) for r in catalog),'duplicate model')
        return dict(row,item=s['item'],category=s['category'],bar=[v['product']],origin_traits=' · '.join(label+' '+v[label] for label in s['labels']),domestic_traits='同条件对照待核。',gap='',verify='按具体型号核对当地版本及安全说明。',verdict='depends',audit_status='spec',audit_scope=['官网所列参数'])
    if kind=='mitutoyo_row':
        require(old and k=='vernier_caliper' and all(v[f]==s[f] for f in ['model','Range','Resolution','Accuracy','Repeatability']),'model mismatch')
        return dict(row,item='数显卡尺',category='五金工具',bar=['Mitutoyo '+v['model']],aliases=['三丰','游标卡尺','Digimatic'],origin_traits='量程 {Range}，分辨率 {Resolution}，精度 {Accuracy}，重复性 {Repeatability}。'.format(**v),domestic_traits='同条件对照待核。',gap='',verify='按具体型号核对规格与校准要求。',verdict='depends',audit_status='spec',audit_scope=['厂家型号行及所列公制规格'])
    row.update(origin_brand='',origin_brand_en='',note='')
    if kind=='nhsa_application':
        require(s['category'] in {r['category'] for r in json.loads(Path('data/drug.json').read_text())['drugs']} and s['form'].strip(),'unknown category or form')
        require(not old and v==s['expected'] and s['form'] in v['name'],'filing mismatch')
        return dict(row,generic=v['name'],category=s['category'],forms=[s['form']],cn=[dict(url=url,**{f:x for f,x in v.items() if f!='indication'})],cn_checked=day,audit_status='cn_scope')
    require(v['brand']==s['brand'] and v['ingredient']==s['ingredient'],'ingredient mismatch')
    if kind=='ema_biosimilar':
        require(old and not old.get('eu_biosimilar') and not old.get('second_url'),'existing association')
        require(old and old['origin_brand_en']==s['reference']==v['reference'] and old['eu_summary']['active'].lower()==v['ingredient'],'reference mismatch')
        return dict(old,source_url=url,second_url=url,verified_on=day,audit_status='partial_pending',eu_biosimilar=v['brand'])
    require(not old and v['holder']==s['holder'] and v['indication']==s['indication'] and 'indicated for the treatment of active psoriatic arthritis' in v['indication'],'indication/holder mismatch')
    forms=[]
    for i,entry in enumerate(s['presentations']):
        require(entry==v['presentation_'+str(i)],'presentation mismatch')
        name,comp,route=entry
        strength=re.search(r' (\d+ mg) ',name)[1]
        require('contains '+strength+' '+v['ingredient'] in comp,'strength mismatch')
        if 'concentrate for solution for infusion' in name and 'for intravenous use only.' in route:
            form='静脉输注用浓缩液'
        elif 'solution for injection' in name and 'subcutaneous injection' in route:
            form='皮下注射用粉末' if 'powder for' in name else '皮下注射液'
        else:raise ValueError('unsupported route')
        forms.append(strength+' '+form)
    require(forms and len(forms)==len(set(forms)),'duplicate forms')
    return dict(row,generic=v['ingredient'].capitalize(),category='免疫与风湿',forms=forms,origin_brand=v['brand']+'（欧盟）',origin_brand_en=v['brand'],origin_company='欧盟上市许可持有人：'+v['holder'],audit_status='scope_verified',audit_scope=['欧盟品牌、成分、持有人和列明的制剂'],note='仅列欧盟说明书中复核的部分规格和途径。不同制剂不可据此互换。')

def gate(row,e):
    s=e['submission'];u=url_for(s);p=e['proof'][u]
    require(set(e['proof'])=={u} and p['kind']==s['kind'] and all(p[k]==x for k,x in s.items()),'source binding')
    require(render(s,p['values'],e['before'],e['date'])==row==e['after'],'unreviewed claim')
    require(e['field_evidence']==details(u,p,e['date']),'field mismatch')

def details(u,p,day):
    return {k:dict(url=u,sha256=p['sha256'],excerpt=x,fragment=p['fragments'][k],date=day) for k,x in p['values'].items()}

def compile_record(s,old,body):
    from evidence import extract
    day=datetime.date.today().isoformat();u=url_for(s)
    v=extract(u,body,s)
    row=render(s,v,old,day)
    fields=[k for k in row if k not in ('id','audit_status','source_url','verified_on','audit_scope') and (not old or old.get(k)!=row[k])]
    p=dict(s,values=v,sha256=sha(body),fragments=fragments(v),fields=fields,excerpt=v)
    review=dict(kind=s['kind'],category=row['category'])
    if s['kind']=='nhsa_application':
        review.update(kind='filing_only',form=row['forms'],clinical_basis={u:v['indication']})
    e=dict(submission=s,review=review,status=row['audit_status'],sha256=digest(row),urls=[u],proof={u:p},date=day,fields=fields,field_evidence=details(u,p,day),source=u,summary=row.get('audit_scope') or review['kind'],before=old,after=row,pending='仅限列明字段，其他地区、生产地及可替代性未核实',review_due='证据变化或90日')
    if old:
        page='tools' if 'item' in old else 'drug'
        e['previous_evidence']=json.loads(Path('audit/'+page+'.json').read_text())[old['id']]
    result=dict(row=row,evidence=e,decision='approved',base=s['base'],reviewed_hash=digest([row,e,s['base']]))
    verify(result,False)
    return result

def inspect_candidate(s,old):
    """Read-only extraction. This output must never become an approval automatically."""
    from evidence import extract
    u=url_for(s)
    body=fetch_proof(u,SUPPLIERS if s['kind'] in TOOLS else MEDICAL)
    if s['kind']=='ema_smpc':
        require(body.startswith(b'%PDF-'),'invalid source')
        raw=subprocess.run(['pdftotext','-layout','-','-'],input=body,timeout=35,capture_output=True,check=True).stdout.decode()
        values=[]
        for b in re.split(r'1\.\s+NAME OF THE MEDICINAL PRODUCT\s+',raw.split('ANNEX II')[0])[1:]:
            t=' '.join(b.split())
            values.append(dict(product=t.split('3. PHARMACEUTICAL FORM')[0][:2000],
                clinical=t.partition('4.1 Therapeutic indications')[2].partition('4.2 Posology')[0][:3000],
                administration=t.partition('Method of administration')[2][:1200],
                holder=t.partition('7. MARKETING AUTHORISATION HOLDER')[2][:250]))
        require(values,'no SmPC sections')
        values={str(i):v for i,v in enumerate(values)}
    else:
        values=extract(u,body,s)
    return dict(id=s['id'],url=u,accessed=str(datetime.date.today()),sha256=sha(body),
                base=digest(old) if old else None,values=values,fragments=fragments(values))

def prepare():
    report=[]; candidates=[]; seen=set()
    write('preparation.json',report)
    for path in sorted(Path('submissions').glob('*.json')):
        for s in json.loads(path.read_text()):
            require(s['decision'] in ('candidate','reviewed') and s['kind'] in KINDS,'unknown decision or source')
            if s['decision']=='candidate' and '--preview' not in sys.argv:continue
            page,key=('tools','items') if s['kind'] in TOOLS else ('drug','drugs')
            k=s['id']
            require(re.fullmatch('[a-z0-9_]{2,80}',k),'invalid id')
            require(k not in seen,'duplicate submission')
            seen.add(k)
            target=Path('audit/approved',page,k+'.json')
            if target.exists():
                require(json.loads(target.read_text())['evidence'].get('submission')==s,'immutable submission')
                continue
            old=next((r for r in json.loads(Path('data/'+page+'.json').read_text())[key] if r['id']==k),None)
            try:
                if s['decision']=='candidate':
                    candidates.append(inspect_candidate(s,old))
                    write('candidate-evidence.json',candidates)
                    continue
                u=url_for(s)
                body=fetch_proof(u,SUPPLIERS if page=='tools' else MEDICAL)
                result=compile_record(s,old,body)
                write(target,result)
                report.append([k,'prepared',sha(body)])
                print('Prepared',k,sha(body),flush=True)
            except Exception as error:
                print('::warning::Not prepared',k,type(error).__name__,flush=True)
                report.append([k,'blocked',type(error).__name__])
            write('preparation.json',report)
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as out:
            print('## 原件复核（候选不自动批准）',file=out)
            print('<pre>'+html.escape(json.dumps(report+candidates,ensure_ascii=False,indent=2)[:60000])+'</pre>',file=out)
    if '--preview' in sys.argv:
        require(all(item[1]=='prepared' for item in report),'blocked submission')

def check():
    results={r[0]:r[1] for r in json.loads(Path('release-result.json').read_text())}
    for k,status,_ in json.loads(Path('preparation.json').read_text()):
        require(status=='prepared' and results.get(k) in ('added','updated'),'publication failed '+k)

if __name__=='__main__':
    check() if '--check' in sys.argv else prepare()
