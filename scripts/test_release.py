import copy, json, unittest
from pathlib import Path
from identity import scan
from release import verify

class Gate(unittest.TestCase):
    def test_integrity(self):
        p=json.loads(Path('audit/approved/drug/cn_ciclo_eye.json').read_text())
        verify(p,False)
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

if __name__=='__main__':unittest.main()
