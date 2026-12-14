"""Run from the repository root. Optionally supply the FDA Orange Book ZIP."""
import csv
import io
import json
import sys
import zipfile
from collections import defaultdict
from pathlib import Path


def catalog(file, key, title):
    html = Path(file).read_text()
    data = json.loads(html.split('application/json">')[1].split('</script>')[0])
    rows = data[key]
    assert len(rows) == data['meta']['count']
    assert f'<b>{len(rows)}</b>' in Path('index.html').read_text()
    for field in ('id', title):
        values = [r[field].strip().casefold() for r in rows]
        assert all(values) and len(values) == len(set(values)), field
    for row in rows:
        assert row['category']
        for field in ('aliases', 'domestic_examples'):
            assert len(row[field]) == len(set(row[field]))
    return rows


drugs = catalog('drug.html', 'drugs', 'generic')
items = catalog('tools.html', 'items', 'item')
assert all(r['forms'] and not any('某药企' in x for x in r['domestic_examples']) for r in drugs)
assert all(r['verdict'] in {'import', 'depends', 'domestic_ok'} and r['verify'] for r in items)
print(len(drugs), len(items))
if len(sys.argv) > 1:
    db = defaultdict(set)
    with zipfile.ZipFile(sys.argv[1]) as archive:
        data = io.StringIO(archive.read('products.txt').decode('latin1'))
        for r in csv.DictReader(data, delimiter='~'):
            if r['Appl_Type'] == 'N' and r['RLD'] == 'Yes':
                db[r['Trade_Name']].add((r['Appl_No'], r['Ingredient'], r['DF;Route']))
    hits = 0
    with open('audit/drugs.tsv', 'w', newline='') as f:
        writer = csv.writer(f, delimiter='\t', lineterminator='\n')
        writer.writerow(['ID', '通用名', '英文商品名', '美国同名参比候选（申请号 / 成分 / 剂型与途径）'])
        for r in drugs:
            brand = r['origin_brand_en']
            candidates = sorted(db[brand.upper()])
            hits += bool(candidates)
            refs = ' | '.join(' / '.join(x) for x in candidates)
            writer.writerow([r['id'], r['generic'], brand or '未收录', refs or '待核'])
    print('FDA name hits', hits)
for name, rows in [('drugs', drugs), ('tools', items)]:
    with open(f'audit/{name}.tsv') as f:
        ids = [line.split('\t')[0] for line in f.read().splitlines()[1:]]
        assert ids == [r['id'] for r in rows]
