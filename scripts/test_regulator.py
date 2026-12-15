import unittest
from urllib.error import HTTPError
from regulator import retrieve, ROOTS


class RegulatorTest(unittest.TestCase):
    def test_backoff_and_scope(self):
        delays = []
        def fetch(url, domains):
            if len(delays) < 2:
                raise HTTPError(url, 429, '', {}, None)
            return '<a href="/item">参比制剂</a><a href="https://example.org">批准</a>'.encode()
        result = retrieve(ROOTS['CDE'], fetch, delays.append)
        self.assertEqual(delays, [2, 4])
        self.assertEqual(result['leads'], {'https://www.cde.org.cn/item': '参比制剂'})

    def test_empty_not_negative(self):
        result = retrieve(ROOTS['NMPA'], lambda *_: b'<body></body>')
        self.assertIn('空正文', result['status'])
        self.assertFalse(result['leads'])


if __name__ == '__main__':
    unittest.main()
