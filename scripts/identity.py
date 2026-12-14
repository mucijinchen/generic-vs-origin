"""Only block confirmed collisions. Treat missing attributes as unknown."""
import re
import unicodedata
from collections import defaultdict


def norm(value):
    s=unicodedata.normalize('NFKC',str(value)).casefold().replace('®','').replace('™','')
    s=re.sub(r'(?<=\d)\s*(毫克|微克|毫升|μg)', lambda m: {'毫克':'mg','微克':'mcg','毫升':'ml','μg':'mcg'}[m[1]],s)
    s=re.sub(r'(?<=\d)\.0+(?=\s*(?:mg|g|ml)\b)','',s)
    s=re.sub(r'\bhcl\b','hydrochloride',s)
    s=s.replace('口腔崩解片','口崩片').replace('錠','片').replace('片剂','片')
    return re.sub(r'\s+', '',s)


def keys(r):
    us = r.get('us_record', {})
    if us:
        yield ('FDA', us['Appl_No'], us['Product_No'])
    for product in r.get('cn', []):
        for number in product['numbers']:
            yield ('CN', norm(number))
    fields = (r.get('ingredient') or us.get('Ingredient'), r.get('salt') or us.get('Ingredient'),
              sorted(r['forms']), r.get('route') or us.get('DF;Route'),
              r.get('strength') or us.get('Strength'))
    if all(fields):
        yield ('formulation', *map(norm, fields))


def scan(rows):
    seen = {}
    candidates = defaultdict(list)
    for r in rows:
        for key in keys(r):
            if key in seen:
                raise ValueError((r['id'],seen[key],key))
            seen[key] = r['id']
        names = [r['generic'],r.get('ingredient',''),r.get('us_record',{}).get('Ingredient','')]
        names += [p['name'] for p in r.get('cn',[])] + r.get('aliases',[])
        names += [r.get('origin_brand',''),r.get('origin_brand_en','')]+[p.get('brand','') for p in r.get('cn',[])]
        for value in sorted(set(map(norm,names))):
            # Loose salt and form matching is review-only, never auto-merge.
            value=re.sub(r'^(盐酸|硫酸|磷酸|甲磺酸|重酒石酸)|(?:hydrochloride|sulfate|fumarate|tartrate)$','',value)
            value=re.sub(r'[(](美国|欧盟|日本)[)]$','',value)
            if value in {'美国参比制剂','待核','未知'}:continue
            value=re.sub(r'(?:tablets?|capsules?|oral solution|injection)$','',value)
            value=re.sub(r'(?:hydrochloride|sulfate|fumarate|tartrate)$','',value)
            core = re.sub(r'(口服溶液|颗粒|口崩片|缓释片|肠溶片|片剂?|胶囊|注射液|软膏|滴眼液)$','',value)
            if len(core)>=2 and not core.isdigit() and r['id'] not in candidates[core]:
                candidates[core].append(r['id'])
    return {k:v for k,v in candidates.items() if len(v)>1}
