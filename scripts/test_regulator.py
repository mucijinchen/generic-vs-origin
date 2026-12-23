import unittest
import io
import zipfile
import hashlib
from urllib.error import HTTPError
from regulator import retrieve, collect, ROOTS, docx_tables, inspect_notice_attachments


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


    @staticmethod
    def fixture(xml=None):
        if xml is None:
            xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   '<w:body><w:tbl><w:tr><w:tc><w:p><w:r><w:t>品名</w:t></w:r></w:p></w:tc>'
                   '<w:tc><w:p><w:r><w:t>规格</w:t></w:r></w:p></w:tc></w:tr>'
                   '<w:tr><w:tc><w:p><w:r><w:t>测试</w:t></w:r><w:r><w:t>品</w:t></w:r></w:p></w:tc>'
                   '<w:tc><w:tcPr><w:vMerge/></w:tcPr><w:p/></w:tc></w:tr>'
                   '</w:tbl></w:body></w:document>')
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as archive:
            archive.writestr('word/document.xml', xml)
        return buf.getvalue()

    def test_docx_preserves_cells_and_merge_flags(self):
        tables = docx_tables(self.fixture())
        self.assertEqual(tables[0][0], [{'text': '品名', 'merged': False},
                                        {'text': '规格', 'merged': False}])
        self.assertEqual(tables[0][1], [{'text': '测试品', 'merged': False},
                                        {'text': '', 'merged': True}])

    def test_docx_rejects_entity_declarations(self):
        with self.assertRaises(ValueError):
            docx_tables(self.fixture('<!DOCTYPE x [<!ENTITY a "bad">]><x/>'))

    def test_docx_only_explicit_final_notice_and_bounded(self):
        body = self.fixture()
        called = []
        def fetch(url, domains):
            called.append(url)
            return body
        root = 'https://www.cde.org.cn'
        final = '国家药监局关于发布仿制药参比制剂目录（第五十三批）的通告（2022年第23号）'
        details = {
            root + '/draft': dict(title=final + '征求意见稿', consultation=True,
                                   attachments={root + '/draft.docx': '目录.docx'}),
            root + '/policy': dict(title='关于发布参比制剂遴选程序的公告', consultation=False,
                                    attachments={root + '/policy.docx': '附件.docx'}),
            root + '/final': dict(title=final, consultation=False,
                                   attachments={root + '/one.docx': '附件.docx',
                                                root + '/two.docx': '附件.docx',
                                                root + '/three.docx': '附件.docx'})}
        result = inspect_notice_attachments(details, fetch)
        self.assertEqual(called, [root + '/one.docx', root + '/two.docx'])
        self.assertEqual(result[called[0]]['sha256'], hashlib.sha256(body).hexdigest())
        self.assertEqual(result[called[0]]['status'], '仅表格线索')
        self.assertEqual(result[called[0]]['notice_url'], root + '/final')
        self.assertNotIn('approved', result[called[0]])

    def test_bad_attachment_retains_error_without_data(self):
        url = 'https://www.cde.org.cn/bad.docx'
        details = {'notice': dict(title='国家药监局关于发布仿制药参比制剂目录（第五十三批）的通告',
                                  consultation=False, attachments={url: '附件.docx'})}
        result = inspect_notice_attachments(details, lambda *_: b'<html>error</html>')
        self.assertEqual(result[url]['status'], '附件待重查')
        self.assertNotIn('tables', result[url])


if __name__ == '__main__':
    unittest.main()
