import unittest
from urllib.error import HTTPError
from regulator import retrieve, collect, ROOTS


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


    def test_notice_attachments_are_leads_only(self):
        body = ('<a href="/notice"><span>参比制剂</span><span>目录</span></a>'
                '<a href="/files/23.docx">国家药品监督管理局2022年第23号通告附件.docx</a>'
                '<a href="/download?id=23">目录.xlsx</a>'
                '<a href="https://example.org/bad.docx">附件.docx</a>'
                '<a href="#top">药品</a>').encode()
        result = retrieve(ROOTS['CDE'], lambda *_: body)
        self.assertEqual(result['leads'], {'https://www.cde.org.cn/notice': '参比制剂目录'})
        self.assertEqual(result['attachments'], {
            'https://www.cde.org.cn/files/23.docx': '国家药品监督管理局2022年第23号通告附件.docx',
            'https://www.cde.org.cn/download?id=23': '目录.xlsx'})
        self.assertNotIn('approved', result)

    def test_notice_budget_prefers_non_consultation_and_deduplicates(self):
        called = []
        drafts = ''.join(f'<a href="/draft{i}">参比制剂征求意见</a>' for i in range(7))
        def fetch(url, domains):
            called.append(url)
            if url == ROOTS['CDE']:
                return (drafts + '<a href="/final">发布参比制剂目录</a>').encode()
            if url == 'https://www.cde.org.cn/final':
                return '<a href="/files/final.docx">附件.docx</a>'.encode()
            return b'<body></body>'
        result = collect(fetch)
        final = 'https://www.cde.org.cn/final'
        self.assertEqual(len(result['notices']), 6)
        self.assertEqual(list(result['notices'])[0], final)
        self.assertFalse(result['notices'][final]['consultation'])
        self.assertEqual(called.count(final), 1)
        self.assertNotIn('https://www.cde.org.cn/files/final.docx', called)
        self.assertIn('https://www.cde.org.cn/files/final.docx',
                      result['notices'][final]['attachments'])


if __name__ == '__main__':
    unittest.main()
