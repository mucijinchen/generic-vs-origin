import copy, json, unittest
from pathlib import Path
from identity import scan
from release import verify

class Gate(unittest.TestCase):
    def test_integrity(self):
        p=json.loads(Path('audit/approved/drug/cn_ciclo_eye.json').read_text())
        verify(p,False,as_of=p['evidence']['date'])
        for key,value in [('decision','candidate'),('reviewed_hash',''),('base','stale')]:
            with self.assertRaises(AssertionError):
                verify({**p,key:value},False)
        q=copy.deepcopy(p)
        q['row']['cn'][0]['brand']='invented'
        with self.assertRaises(AssertionError):
            verify(q,False)

    def test_identity(self):
        a=dict(id='a',generic='测试',forms=['片'],salt='盐酸',ingredient='A',route='oral',strength='1 mg')
        b=dict(a,id='b',generic='测试片',strength='1mg')
        with self.assertRaises(ValueError):scan([a,b])
        for key,value in [('route','topical'),('forms',['胶囊']),('salt','钠'),('strength','2 mg')]:
            scan([a,{**b,key:value}])
        with self.assertRaises(ValueError):
            scan([dict(r,cn=[dict(name='测试',numbers=['H12345678'])]) for r in (a,dict(b,strength='2mg'))])


    def test_recomputed_hash_does_not_validate_claim(self):
        from release import digest
        for field,value in [('brand','随意品牌'),('holder','误配企业'),('numbers',['H20240000'])]:
            p=json.loads(Path('audit/approved/drug/cn_ciclo_eye.json').read_text())
            p['row']['cn'][0][field]=value
            p['evidence']['sha256']=digest(p['row'])
            p['reviewed_hash']=digest([p['row'],p['evidence'],None])
            with self.assertRaises(ValueError):
                verify(p,False,as_of=p['evidence']['date'])

    def test_source_boundaries(self):
        from evidence import host,MEDICAL,download
        from unittest.mock import patch
        for name in ['www.nmpa.gov.cn','www.cde.org.cn','dailymed.nlm.nih.gov']:
            self.assertEqual(host('https://'+name+'/a',MEDICAL),name)
        for bad in ['http://www.cde.org.cn/','https://www.nmpa.gov.cn.evil.test/',
                    'https://www.nmpa.gov.cn@localhost/','https://www.mi.com/',
                    'https://www.cde.org.cn:8443/','https://127.0.0.1/']:
            with self.assertRaises(ValueError):host(bad,MEDICAL)
        with patch('socket.getaddrinfo',return_value=[(None,None,None,None,('127.0.0.1',443))]):
            with self.assertRaises(ValueError):download('https://www.mi.com/')

    def test_field_drift(self):
        from evidence import extract,fragments,check_snapshot
        url='https://www.mi.com/global/product/example/specs/'
        body=b'<span>Example</span><span>Model</span><span>AB123</span><span>Power</span><span>100W</span>'
        spec=dict(kind='mi_spec',labels=['Model','Power'])
        spec['values']=extract(url,body,spec)
        spec['fragments']=fragments(spec['values'])
        self.assertTrue(check_snapshot(url,b'<nav>menu</nav>'+body,spec))
        self.assertFalse(check_snapshot(url,body.replace(b'100W',b'90W'),spec))

    def test_retry(self):
        from release import fetch_proof
        from unittest.mock import patch
        from urllib.error import HTTPError
        with patch('release.time.sleep'),patch('release.download',side_effect=[TimeoutError(),b'ok']) as mock:
            self.assertEqual(fetch_proof('url',set()),b'ok')
            self.assertEqual(mock.call_count,2)
        for err in (HTTPError('url',403,'denied',{},None),ValueError('untrusted URL')):
            with patch('release.download',side_effect=err) as mock:
                with self.assertRaises(type(err)): fetch_proof('url',set())
                self.assertEqual(mock.call_count,1)

    def test_names(self):
        from identity import norm
        self.assertEqual(norm('2.0 毫克'),norm('2 mg'))
        self.assertEqual(norm('A HCl'),norm('a hydrochloride'))
        self.assertEqual(norm('甲口腔崩解片'),norm('甲口崩片'))

    def test_intake_rejects_mismatched_review(self):
        from intake import render
        s=json.loads(Path('submissions/pr2.json').read_text())[1]
        values={k:s[k] for k in ['brand','ingredient','indication','holder']}
        values.update({'presentation_'+str(i):v for i,v in enumerate(s['presentations'])})
        row=render(s,values,None,s['date'])
        self.assertEqual(row['forms'],['130 mg 静脉输注用浓缩液','45 mg 皮下注射液'])
        for diff in [dict(holder='unrelated'),dict(ingredient='other'),dict(decision='candidate'),dict(base='old')]:
            with self.assertRaises(ValueError):render({**s,**diff},values,None,s['date'])
        with self.assertRaises(ValueError):render(s,values,None,'2027-06-01')

    def test_intake_boundaries(self):
        from intake import url_for,extract_review,PIM
        for s in [dict(kind='ema_smpc',brand='../bad'),dict(kind='mi_spec',slug='xiaomi-../../a'),dict(kind='nhsa_application',code='bad')]:
            with self.assertRaises(ValueError):url_for(s)
        with self.assertRaises(ValueError):extract_review(PIM,b'<tr><td>500-196-32</td></tr>',dict(kind='mitutoyo_row',model='500-196-32'))
        s=json.loads(Path('submissions/pr2.json').read_text())[2]
        with self.assertRaises(ValueError):extract_review(url_for(s),b'Benepali contains the active substance etanercept. Enbrel is mentioned.',s)

    def test_cloud_preview(self):
        from intake import inspect_candidate
        from unittest.mock import patch
        s=dict(id='mi_fixture',kind='mi_spec',slug='xiaomi-fixture',labels=['Power'],decision='candidate')
        with patch('intake.fetch_proof',return_value=b'<span>Xiaomi Fixture</span><span>Power</span><span>10 W</span>'):
            result=inspect_candidate(s,None)
            self.assertEqual(result['values']['Power'],'10 W')
            self.assertNotIn('decision',result)

if __name__=='__main__':unittest.main()
