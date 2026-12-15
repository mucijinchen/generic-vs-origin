"""Count evidence coverage by ID and jurisdiction, never assign origin status."""
import collections
import json
from pathlib import Path


def load(name):
    return json.loads(Path(name).read_text())


def progress():
    markets = load('audit/markets.json')
    logs = load('audit/drug.json')
    snapshot = load('audit/origin.json')
    origin = snapshot['records']
    batches = {r['id']:r for path in Path('audit/batches').glob('*.json')
               for r in load(path)['records']}
    fields = collections.defaultdict(list)
    regions = collections.Counter()
    seen_dins = {}
    stale = []
    records = {}
    for row in load('data/drug.json')['drugs']:
        key = row['id']
        log = logs[key]
        m = markets['records'].get(key, {})
        if m and m['sha256'] != log['sha256']:
            stale.append(key)
            m = {}
        current = origin.get(key, {}).get('sha256') == log['sha256']
        evidence = set()
        if current:
            batch = batches.get(key, {})
            if batch.get('baseline_sha256') == log['sha256']:
                if set(batch['accepted']) & {'FDA','EMA'}:
                    evidence.update(['境外商品名','境外成分','境外登记号'])
                if 'FDA' in batch['accepted']:
                    evidence.update(['境外途径','境外剂型','境外规格','美国申请人'])
                if 'EMA' in batch['accepted']:
                    evidence.add('欧盟目录企业')
            if not (m.get('US') or m.get('ES') or key == 'valproate_magnesium'):
                if snapshot['names']['records'].get(key, {}).get('exact'):
                    evidence.update(['境外商品名','境外成分','境外登记号'])
        for product in m.get('CA', []):
            if seen_dins.setdefault(product['DIN'], key) != key:
                raise ValueError('DIN assigned to multiple records: ' + product['DIN'])
            assert len(product['DIN']) == 8 and product['DIN'].isdigit()
            assert product['ingredients'] and product['DIN_owner']
            evidence.update(['加拿大 DIN 持有者', '境外商品名', '境外成分', '境外登记号'])
            if product['form']:
                evidence.add('境外剂型')
            if product['route']:
                evidence.add('境外途径')
            if all(x[1] and x[2] for x in product['ingredients']):
                evidence.add('境外规格')
        if 'ES' in m:
            es = m['ES']
            assert es['query'] in markets['search'] and es['number']
            assert not (es.get('conflict') and es.get('strength'))
            for name, label in [('holder','西班牙上市许可持有人'), ('ingredient','境外成分'),
                                ('name','境外商品名'), ('number','境外登记号'),
                                ('route','境外途径'), ('strength','境外规格'), ('form','境外剂型')]:
                if es.get(name):
                    evidence.add(label)
        us = m.get('US') or row.get('us_record')
        if us:
            evidence.update(['境外商品名','境外成分','境外登记号','境外途径','境外剂型','境外规格'])
            if us.get('Applicant_Full_Name'):
                evidence.add('美国申请人')
        if row.get('eu_summary'):
            evidence.update(['境外商品名','境外成分','境外登记号','欧盟目录企业'])
        for product in row.get('cn', []):
            if product.get('numbers'):
                evidence.add('医保申报列明文号')
            if product.get('holder'):
                evidence.add('医保申报持有人或授权企业')
        if log['source'] == '国家医保局2026年公示申报材料':
            evidence.update(['医保申报持有人或授权企业','医保申报大陆首次上市时间'])
        if '研发沿革' in log['fields']:
            evidence.add('企业原件支持研发沿革')
        if current and origin[key].get('history'):
            evidence.add('企业历史或产品公告')
        if current and origin[key].get('status') == '存在争议':
            evidence.add('字段冲突')
        for field in sorted(evidence):
            fields[field].append(key)
        for region in ('CA','ES','US'):
            if m.get(region):
                regions[region] += 1
        records[key] = sorted(evidence)
        for label, review in log.get('regulatory_decisions', {}).items():
            if (label in {'NMPA 现行批准确认','CDE 正式参比身份确认','全链条原研身份确认'}
                    and review.get('decision') == 'reviewed'
                    and review.get('row_sha256') == log['sha256']
                    and review.get('date') and review.get('excerpt')
                    and review.get('url') in log.get('proof', {})):
                fields[label].append(key)
                records[key].append(label)
    for field in ['NMPA 现行批准确认','CDE 正式参比身份确认','全链条原研身份确认']:
        fields.setdefault(field, [])
    return dict(total=len(records), markets=regions, stale=stale,
                count={k:len(v) for k,v in sorted(fields.items())}, records=records)


if __name__ == '__main__':
    report = progress()
    print(json.dumps(report['count'], ensure_ascii=False))
    Path('field-progress.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
