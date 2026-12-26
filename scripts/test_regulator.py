import unittest
import io
import zipfile
import hashlib
from http.client import IncompleteRead
from urllib.error import HTTPError
from regulator import (retrieve, collect, ROOTS, WORD_NS, docx_tables, inspect_docx,
                       inspect_notice_attachments)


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
        details = {'https://www.cde.org.cn/notice': dict(
            title='国家药监局关于发布仿制药参比制剂目录（第五十三批）的通告',
            consultation=False, attachments={url: '附件.docx'})}
        result = inspect_notice_attachments(details, lambda *_: b'<html>error</html>')
        self.assertEqual(result[url]['status'], '附件待重查')
        self.assertNotIn('tables', result[url])


# Synthetic OOXML only. The real announcement is verified separately, offline.
def _sdt(content):
    return f'<w:sdt><w:sdtPr/><w:sdtContent>{content}</w:sdtContent></w:sdt>'


def _p(text):
    return f'<w:p><w:r><w:t>{text}</w:t></w:r></w:p>'


def _tc(content):
    return f'<w:tc>{content}</w:tc>'


def _tr(content):
    return f'<w:tr>{content}</w:tr>'


def _tbl(content):
    return f'<w:tbl>{content}</w:tbl>'


def _table(text):
    return _tbl(_tr(_tc(_p(text))))


def _xml(blocks):
    return (f'<w:document xmlns:w="{WORD_NS[1:-1]}">'
            f'<w:body>{blocks}</w:body></w:document>')


def _doc(blocks):
    return RegulatorTest.fixture(_xml(blocks))


def _archive(*entries, method=zipfile.ZIP_STORED):
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', compression=method) as archive:
        for path, content in entries:
            archive.writestr(path, content)
    return output.getvalue()


class DocxRegression(unittest.TestCase):
    root = 'https://www.cde.org.cn'
    final = '国家药监局关于发布仿制药参比制剂目录（第五十三批）的通告（2022年第23号）'
    part = 'word/document.xml'

    def inspect(self, raw):
        return inspect_docx(self.root + '/x.docx', lambda *_: raw)

    def rejected(self, raw):
        result = self.inspect(raw)
        self.assertEqual(result['status'], '附件待重查')
        self.assertEqual(result['sha256'], hashlib.sha256(raw).hexdigest())
        self.assertTrue(result['reason'])
        self.assertNotIn('tables', result)
        self.assertNotIn('cell_details', result)

    def test_mixed_blocks_preserve_order_and_duplicates(self):
        xml = (_sdt(_table('甲')) + _p('非表格') + _table('乙') +
               '<w:customXml>' + _sdt(_table('甲')) + '</w:customXml>')
        tables = docx_tables(_doc(xml))
        self.assertEqual([t[0][0]['text'] for t in tables], ['甲', '乙', '甲'])

    def test_row_cell_paragraph_and_run_controls(self):
        run = _sdt('<w:r><w:t>乙</w:t></w:r>')
        body = _sdt(_p('甲')) + '<w:p><w:hyperlink>' + run + '</w:hyperlink></w:p>'
        cells = _tc(_p('首')) + _sdt(_tc(body)) + _tc('<w:p/>')
        block = _tbl(_tr(_tc(_p('表头'))) + _sdt(_tr(cells)))
        rows = docx_tables(_doc(block))[0]
        self.assertEqual([[c['text'] for c in r] for r in rows], [['表头'], ['首', '甲\n乙', '']])

    def test_inline_breaks_not_paragraph_tab_stops(self):
        text = ('<w:p><w:pPr><w:tabs><w:tab/></w:tabs></w:pPr><w:r>'
                '<w:t>2</w:t><w:br/><w:t>5</w:t><w:tab/><w:t>mg</w:t><w:cr/>'
                '<w:t xml:space="preserve"> 甲 </w:t></w:r></w:p><w:p/>')
        cell = docx_tables(_doc(_tbl(_tr(_tc(text)))))[0][0][0]
        self.assertEqual(cell['text'], '2\n5\tmg\n 甲 \n')

    def test_numbering_and_vertical_alignment_are_annotated_not_inferred(self):
        first = ('<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/>'
                 '</w:numPr></w:pPr></w:p>')
        second = (_p('甲') + '<w:p><w:r><w:rPr><w:vertAlign w:val="superscript"/>'
                  '</w:rPr><w:t>2</w:t></w:r><w:r><w:rPr><w:vertAlign w:val="subscript"/>'
                  '</w:rPr><w:t>12</w:t></w:r></w:p>')
        result = self.inspect(_doc(_table('前') + _tbl(_tr(_tc(first) + _tc(second)))))
        self.assertEqual([c['text'] for c in result['tables'][1][0]], ['', '甲\n212'])
        self.assertEqual(result['cell_details'], [
            dict(table=2, row=1, cell=1, numbering=[dict(paragraph=1, numId='1', ilvl='0')]),
            dict(table=2, row=1, cell=2, vertical_align=[
                dict(start=2, end=3, value='superscript'),
                dict(start=3, end=5, value='subscript')])])

    def test_merge_markers_do_not_expand_or_copy(self):
        def marked(props, text):
            return _tc('<w:tcPr>' + props + '</w:tcPr>' + _p(text))
        row1 = (marked('<w:gridSpan w:val="2"/><w:vMerge w:val="restart"/>', 'A') +
                marked('<w:hMerge w:val="restart"/>', 'B') + marked('<w:hMerge/>', ''))
        row2 = (marked('<w:gridSpan w:val="2"/><w:vMerge/>', '') +
                _tc(_p('C')) + _tc(_p('D')))
        r = self.inspect(_doc(_tbl(_tr(row1) + _tr(row2))))
        self.assertEqual([[c['text'] for c in row] for row in r['tables'][0]],
                         [['A', 'B', ''], ['', 'C', 'D']])
        self.assertEqual([d['merge'] for d in r['cell_details']], [
            dict(gridSpan='2', vMerge='restart'), dict(hMerge='restart'),
            dict(hMerge=None), dict(gridSpan='2', vMerge=None)])

    def test_no_table_is_distinct_from_incomplete_structure(self):
        result = self.inspect(_doc(_sdt(_p('正文'))))
        self.assertEqual(result['status'], '未提取表格')
        self.assertEqual(result['tables'], [])
        for bad in (_tbl(''), _tbl(_tr('')), _tbl(_tr(_tc(''))),
                    '<w:sdt/>', '<w:sdt><w:sdtContent/><w:sdtContent/></w:sdt>',
                    '<w:sdt><w:sdtPr><w:showingPlcHdr/></w:sdtPr><w:sdtContent>' +
                    _table('占位') + '</w:sdtContent></w:sdt>'):
            with self.subTest(bad=bad):
                self.rejected(_doc(_table('A') + bad))

    def test_nested_tables_rejected_even_behind_wrappers(self):
        for nested in (_table('B'), _sdt(_table('B')), '<w:customXml>' + _table('B') +
                       '</w:customXml>', '<w:p><w:r><w:txbxContent>' + _table('B') +
                       '</w:txbxContent></w:r></w:p>'):
            with self.subTest(nested=nested[:20]):
                self.rejected(_doc(_table('首表') + _tbl(_tr(_tc(_p('A') + nested)))))

    def test_ambiguous_markup_never_returns_partial_data(self):
        for node in ('<w:ins>' + _table('B') + '</w:ins>', '<w:altChunk/>',
                     '<w:del>' + _table('B') + '</w:del>',
                     '<x:other xmlns:x="urn:test">' + _table('B') + '</x:other>',
                     '<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/'
                     'markup-compatibility/2006"><mc:Fallback>' + _table('B') +
                     '</mc:Fallback></mc:AlternateContent>',
                     _tbl(_tr(_tc('<w:p><w:r><w:sym/></w:r></w:p>'))),
                     _tbl(_tr(_tc('<w:tcPr>' + _table('B') + '</w:tcPr><w:p/>')))):
            with self.subTest(node=node[:30]):
                self.rejected(_doc(_table('A') + node))

    def test_bad_merge_properties(self):
        for token in ('<w:gridSpan/>', '<w:gridSpan w:val="0"/>', '<w:gridSpan w:val="33"/>',
                      '<w:gridSpan w:val="a"/>', '<w:hMerge w:val="invalid"/>',
                      '<w:vMerge/><w:vMerge/>', '<w:vMerge/></w:tcPr><w:tcPr><w:hMerge/>'):
            with self.subTest(token=token):
                body = '<w:tcPr>' + token + '</w:tcPr><w:p/>'
                self.rejected(_doc(_tbl(_tr(_tc(body)))))
        span = _tc('<w:tcPr><w:gridSpan w:val="32"/></w:tcPr><w:p/>')
        self.rejected(_doc(_tbl(_tr(span + _tc('<w:p/>')))))

    def test_wrappers_cannot_hide_metadata(self):
        for payload in (
                _sdt('<w:tcPr><w:gridSpan w:val="2"/></w:tcPr><w:p/>'),
                '<w:p>' + _sdt('<w:pPr><w:numPr/></w:pPr><w:r/>') + '</w:p>',
                '<w:p><w:r><w:br>unexpected</w:br></w:r></w:p>',
                '<w:p><w:r><w:rPr><w:vertAlign w:val="other"/></w:rPr></w:r></w:p>',
                '<w:tcPr><w:hMerge val="restart"/></w:tcPr><w:p/>',
                '<w:sdt>mixed<w:sdtContent><w:p/></w:sdtContent></w:sdt>'):
            with self.subTest(payload=payload):
                self.rejected(_doc(_tbl(_tr(_tc(payload)))))

    def test_declared_grid_and_grid_gaps(self):
        row = _tr(_tc('<w:p/>'))
        self.rejected(_doc(_tbl('<w:tblGrid>' + '<w:gridCol/>' * 33 + '</w:tblGrid>' + row)))
        for attr in ('gridBefore', 'gridAfter'):
            props = f'<w:trPr><w:{attr} w:val="1"/></w:trPr>'
            self.rejected(_doc(_tbl(_tr(props + _tc('<w:p/>')))))

    def test_crc_failure_and_valid_deflate(self):
        xml = _xml(_table('unique-text'))
        raw = _archive((self.part, xml))
        self.rejected(raw.replace(b'unique-text', b'unique-tExt', 1))
        for header in ('', '<?xml version="1.0" encoding="utf-8"?>'):
            raw = _archive((self.part, ('\ufeff' + header + xml).encode()),
                           method=zipfile.ZIP_DEFLATED)
            self.assertEqual(self.inspect(raw)['status'], '仅表格线索')

    def test_failed_fetch_uses_budget_and_keeps_second_notice(self):
        a, b, c = [self.root + '/' + x + '.docx' for x in 'abc']
        called = []
        def fetch(url, domains):
            called.append(url)
            if url == a:
                raise TimeoutError('internal transport detail')
            return _doc(_table('ok'))
        details = {self.root + '/n1': dict(title=self.final, consultation=False,
                                            attachments={a: 'a.docx'}),
                   self.root + '/n2': dict(title=self.final, consultation=False,
                                            attachments={a: 'a.docx', b: 'b.docx', c: 'c.docx'})}
        r = inspect_notice_attachments(details, fetch)
        self.assertEqual(called, [a, b])
        self.assertEqual(r[a]['status'], '附件待重查')
        self.assertNotIn('internal', str(r[a]))
        self.assertEqual(r[b]['status'], '仅表格线索')

    def test_global_limits_apply_across_wrappers_and_tables(self):
        row = _tr(_tc('<w:p/>'))
        cells = _tc('<w:p/>') * 32
        valid = _tbl(row * 499) + _sdt(_tbl(_tr(cells)))
        self.assertEqual(len(docx_tables(_doc(valid))[1][0]), 32)
        self.rejected(_doc(valid + _table('多')))
        self.rejected(_doc(_tbl(_tr(cells + _sdt(_tc('<w:p/>'))))))
        self.assertEqual(len(docx_tables(_doc(_table('字'*2000)))[0][0][0]['text']), 2000)
        self.rejected(_doc(_sdt(_table('字'*2001))))
        self.rejected(_doc(_tbl(_tr(_tc(_p('字'*2000) + '<w:p/>')))))
        deep = _table('甲')
        for _ in range(20):
            deep = _sdt(deep)
        self.rejected(_doc(deep))

    def test_invalid_xml_and_body(self):
        xml = _xml(_table('A'))
        for malformed in (b'\xff', xml[:-8], xml.encode('utf-16'), '<x/>',
                          '<?xml version="1.0" encoding="UTF-16"?>' + xml,
                          '<!DOCTYPE x>' + xml, xml.replace('<w:body>', '<w:body/><w:body>'),
                          xml.replace('w:body', 'w:missing')):
            with self.subTest(prefix=str(malformed)[:50]):
                self.rejected(RegulatorTest.fixture(malformed))

    def test_container_and_document_limits(self):
        entry = (self.part, _xml(_table('A')))
        with self.assertWarns(UserWarning):
            duplicate = _archive(entry, entry)
        for raw in (b'<html>not a file</html>', b'', _archive(('other', 'x')), duplicate,
                    _archive((self.part, b'')), _archive(entry)[:-16],
                    _archive((self.part, b' '*4_000_001), method=zipfile.ZIP_DEFLATED),
                    _archive(entry, method=zipfile.ZIP_BZIP2)):
            with self.subTest(size=len(raw)):
                self.rejected(raw)

    def test_corrupt_deflate_does_not_abort_next_attachment(self):
        # Fixed local header length, ASCII filename and no extra data in this fixture.
        raw = bytearray(_archive((self.part, _xml(_table('坏'))), method=zipfile.ZIP_DEFLATED))
        raw[30 + len(self.part)] = 7  # Invalid compressed block type.
        a, b = self.root + '/a.docx', self.root + '/b.docx'
        details = {self.root + '/notice': dict(title=self.final, consultation=False,
                                               attachments={a: 'A.docx', b: 'B.docx'})}
        result = inspect_notice_attachments(details, lambda link, _: bytes(raw) if link == a
                                            else _doc(_table('好')))
        self.assertEqual(result[a]['status'], '附件待重查')
        self.assertNotIn('tables', result[a])
        self.assertEqual(result[b]['tables'][0][0][0]['text'], '好')

    def test_transport_failure_has_no_digest_or_data(self):
        def broken(*args):
            raise IncompleteRead(b'partial')
        result = inspect_docx(self.root + '/file.docx', broken)
        self.assertEqual(result['status'], '附件待重查')
        self.assertNotIn('sha256', result)
        self.assertNotIn('tables', result)
        self.assertNotIn('partial', str(result))

    def test_restricted_sources_and_notice_titles(self):
        def forbidden(*args):
            self.fail('untrusted or non-final attachment fetched')
        for suffix in ('征求意见稿', '（草案）', '撤销通知', '补充说明'):
            notice = dict(title=self.final + suffix, consultation=False,
                          attachments={self.root + '/item.docx': '附件.docx'})
            self.assertEqual(inspect_notice_attachments({self.root: notice}, forbidden), {})
        draft = dict(title=self.final, consultation=False, attachments={
            self.root + '/a.docx': '征 求 意 见稿.docx',
            self.root + '/%E8%8D%89%E6%A1%88.docx': '附件.docx'})
        self.assertEqual(inspect_notice_attachments({self.root: draft}, forbidden), {})
        for bad in ('https://example.org', 'http://www.cde.org.cn', 'https://127.0.0.1'):
            self.assertEqual(inspect_docx(bad + '/a.docx', forbidden)['status'], '附件待重查')
            notice = dict(title=self.final, consultation=False,
                          attachments={self.root + '/a.docx': '附件.docx'})
            self.assertEqual(inspect_notice_attachments({bad: notice}, forbidden), {})

    def test_realistic_link_shape_budget_and_read_only_contract(self):
        link = self.root + '/main/att/download/example'
        other = self.root + '/second%2EDOCX'
        called = []
        def fetch(url, domains):
            called.append(url)
            if url == ROOTS['CDE']:
                return ''.join(f'<a href="/n{i}">{self.final}</a>' for i in (1, 2)).encode()
            if url == self.root + '/n1':
                return (f'<a href="https://[">坏链接</a><a href="{link}"><span>测试</span>'
                        '通告附件.docx</a>').encode()
            if url == self.root + '/n2':
                return (f'<a href="{link}">重复.docx</a><a href="{other}">表</a>'
                        '<a href="/third.docx">三.docx</a>').encode()
            if url in (link, other):
                return _doc(_sdt(_table('甲')))
            return b'<body></body>'
        result = collect(fetch)['attachment_review']
        self.assertEqual(list(result), [link, other])
        self.assertEqual(called.count(link), 1)
        self.assertEqual(len(called), len(ROOTS) + 2 + 2)
        self.assertEqual(result[link]['notice_url'], self.root + '/n1')
        self.assertEqual(result[link]['status'], '仅表格线索')
        self.assertEqual(set(result[link]), {'url', 'status', 'sha256', 'tables',
                                             'notice_url', 'notice_title'})


class DiscoveryTests(unittest.TestCase):
    site = 'https://www.cde.org.cn'
    notice = site + '/yzxpj/news/viewInfoCommon/' + 'a' * 32
    title = '国家药监局关于发布仿制药参比制剂目录（第五十七批）的通告（2022年第38号）'
    doc = site + '/yzxpj/att/download/' + '1' * 32

    def test_priority_and_dynamic_index_have_one_shared_budget(self):
        called = []
        def fetch(url, domains):
            called.append(url)
            if url == ROOTS['CDE']:
                return ''.join(f'<a href="/policy{i}">参比制剂遴选</a>'
                               for i in range(7)).encode()
            if url == self.notice:
                return (f'<title>{self.title}</title><a href="{self.doc}">'
                        '2022年第38号通告附件.docx</a>').encode()
            if url == self.doc:
                return _doc(_sdt(_table('测试')))
            return b'<body></body>'
        index = lambda: dict(leads={self.notice: self.title})
        output = collect(fetch, search_index=index)
        self.assertEqual(len(output['notices']), 6)
        self.assertEqual(next(iter(output['notices'])), self.notice)
        self.assertEqual(len(called), len(ROOTS) + 6 + 1)
        self.assertEqual(called.count(self.doc), 1)
        self.assertEqual(output['attachment_review'][self.doc]['status'], '仅表格线索')

    def test_index_is_not_called_when_primary_has_formal_notice(self):
        spaced = self.title.replace('年', '年 ')
        def fetch(url, domains):
            if url == ROOTS['CDE']:
                return f'<a href="{self.notice}">{spaced}</a>'.encode()
            if url == self.notice:
                return f'<h1>{self.title}</h1><a href="{self.doc}">附件.docx</a>'.encode()
            if url == self.doc:
                return _doc(_table('合成'))
            return b''
        data = collect(fetch, search_index=lambda: self.fail('redundant search'))
        self.assertIn(self.doc, data['attachment_review'])

    def test_index_title_must_be_present_and_consistent(self):
        for heading in ('', self.title + '（征 求 意 见稿）', self.title.replace('七', '六'),
                        '网站首页', 'x' * 280 + '草稿', self.title + '</title><h1>撤回</h1><title>'):
            with self.subTest(heading=heading):
                def fetch(url, domains):
                    if url == self.doc:
                        self.fail('conflicting notice downloaded')
                    if url == self.notice:
                        return f'<title>{heading}</title><a href="{self.doc}">附件.docx</a>'.encode()
                    return b''
                result = collect(fetch, search_index=lambda: dict(leads={self.notice: self.title}))
                self.assertTrue(result['notices'][self.notice]['blocked_notice'])
                self.assertEqual(result['attachment_review'], {})

    def test_failed_search_is_visible_not_a_negative_finding(self):
        status = dict(status='待重查', reason='TimeoutError', leads={})
        item = collect(lambda *_: b'', search_index=lambda: status)
        self.assertEqual(item['roots']['CDE专栏检索'], status)
        self.assertEqual(item['attachment_review'], {})

    def test_search_checks_all_addresses_before_browser_start(self):
        from cde_index import search
        from unittest.mock import patch
        public = (2, 1, 6, '', ('8.8.8.8', 443))
        local = (2, 1, 6, '', ('127.0.0.1', 443))
        with patch('cde_index.socket.getaddrinfo', return_value=[public, local]):
            record = search()
        self.assertEqual(record['stage'], '解析域名')
        self.assertEqual(record['status'], '待重查')
        self.assertEqual(record['leads'], {})

    def test_index_http_failure_keeps_stage_without_response_body(self):
        from cde_index import _read_index, SECTION
        from unittest.mock import Mock
        chrome, route, record = Mock(), Mock(), {}
        context = chrome.launch.return_value.new_context.return_value
        route.request.url, route.request.method = SECTION, 'GET'
        route.request.resource_type, route.request.post_data = 'document', None
        route.fetch.return_value.status = 403
        route.fetch.return_value.body.return_value = b'denied'
        def request(*args, **kwargs):
            context.route.call_args.args[1](route)
            raise OSError('failed')
        context.new_page.return_value.goto.side_effect = request
        with self.assertRaises(OSError):
            _read_index(chrome, OSError, record)
        self.assertEqual(record, dict(stage='打开专栏', http_status=403))
        route.fetch.assert_called_once_with(max_redirects=0, timeout=10000)
        route.abort.assert_called_once()
        route.fulfill.assert_not_called()
        chrome.launch.return_value.close.assert_called_once()

    def test_conflicting_draft_duplicate_cannot_be_relabelled(self):
        for warning in ('征 求 意 见稿.docx', 'x'*280 + '草案.docx',
                        '附件.docx</a><a title="撤回" href="/dup.docx">附件.docx'):
            with self.subTest(warning=warning[-15:]):
                def fetch(url, domains):
                    if url == ROOTS['CDE']:
                        return f'<a href="{self.notice}">{self.title}</a>'.encode()
                    if url == self.notice:
                        return (f'<title>{self.title}</title><a href="/dup.docx">{warning}</a>'
                                '<a href="/dup.docx">附件.docx</a>').encode()
                    if url.endswith('docx'):
                        self.fail('draft fetched')
                    return b''
                self.assertFalse(collect(fetch)['attachment_review'])

    def test_index_links_are_public_detail_urls_only(self):
        from cde_index import index_links, _allow, SECTION, RESULTS, QUERIES
        from urllib.parse import urlencode
        path = self.notice[len(self.site):]
        pairs = [(path, self.title), (self.notice, self.title), (self.doc, self.title),
                 ('https://example.org' + path, self.title), ('javascript:bad', self.title),
                 (self.notice + '#fragment', self.title), ('http://www.cde.org.cn' + path, self.title)]
        rows = [(url, title, '点击查看') for url, title in pairs]
        self.assertEqual(index_links(rows), ({self.notice: self.title}, []))
        self.assertEqual(index_links(rows + [(path, '草案', '')])[1], [self.notice])
        self.assertEqual(index_links(rows + [(path, '字' * 281, '')])[1], [self.notice])
        self.assertEqual(index_links(rows + [(path, self.title, '撤回')])[1], [self.notice])
        self.assertTrue(_allow(SECTION, 'GET', 'document'))
        body = urlencode({'q': QUERIES[0]})
        self.assertTrue(_allow(RESULTS, 'POST', 'document', body))
        self.assertTrue(_allow(self.site + '/yzxpj/search', 'POST', 'xhr', body))
        self.assertFalse(_allow(RESULTS, 'POST', 'document', body + 'extra'))
        self.assertFalse(_allow(RESULTS, 'POST', 'document', 'q=other'))
        for u in (self.doc, self.notice, 'https://example.org/a', 'http://www.cde.org.cn/a'):
            self.assertFalse(_allow(u, 'GET', 'document'))
            self.assertFalse(_allow(u, 'GET', 'xhr'))

        self.assertFalse(_allow(self.site + '/other', 'POST', 'xhr'))
        self.assertFalse(_allow(self.site + '/yzxpj/a.docx', 'GET', 'fetch'))
        self.assertFalse(_allow(self.site + '/yzxpj/search', 'POST', 'xhr', 'q=unrelated'))

    def test_shared_link_under_conflicting_notice_is_not_fetched(self):
        def forbidden(*args):
            self.fail('ambiguous source')
        for copy in (dict(consultation=True), dict(blocked_notice=True),
                     dict(headings=['公开征求意见']), dict(attachments={self.doc: '草案.docx'})):
            safe = dict(consultation=False, title=self.title, attachments={self.doc: '附件.docx'})
            details = {self.notice: safe, self.site + '/other': dict(safe, **copy)}
            self.assertEqual(inspect_notice_attachments(details, forbidden), {})

    def test_draft_attachment_in_root_cannot_reappear_in_notice(self):
        def fetch(url, domains):
            if url == ROOTS['CDE']:
                return (f'<a href="{self.notice}">{self.title}</a>'
                        f'<a href="{self.doc}">草案.docx</a>').encode()
            if url == self.notice:
                return f'<h1>{self.title}</h1><a href="{self.doc}">附件.docx</a>'.encode()
            if url == self.doc:
                self.fail('draft downloaded')
            return b''
        self.assertEqual(collect(fetch)['attachment_review'], {})

    def test_numbered_chemical_string_retains_struck_subscript(self):
        def make(mark):
            run = ('<w:p><w:r><w:t>甲N</w:t></w:r><w:r><w:rPr>' + mark +
                   '<w:vertAlign w:val="subscript"/></w:rPr><w:t>4</w:t></w:r></w:p>')
            return inspect_docx(self.doc, lambda *_: _doc(_tbl(_tr(_tc(run)))))
        for flag, kind, enabled in (('<w:strike/>', 'strike', True),
                                    ('<w:dstrike w:val="on"/>', 'dstrike', True),
                                    ('<w:strike w:val="0"/>', 'strike', False)):
            result = make(flag)
            self.assertEqual(result['tables'][0][0][0]['text'], '甲N4')
            detail = result['cell_details'][0]
            self.assertEqual(detail['strikethrough'],
                             [dict(start=2, end=3, kind=kind, enabled=enabled)])
            self.assertEqual(detail['vertical_align'],
                             [dict(start=2, end=3, value='subscript')])
        self.assertEqual(make('<w:strike w:val="other"/>')['status'], '附件待重查')


class ReprintTests(unittest.TestCase):
    """Synthetic pages and documents. No network, credentials or published records."""
    from shaanxi import ROOT as base
    title = '国家药监局关于发布仿制药参比制剂目录(第十批)的通告'
    heading = '化学仿制药参比制剂目录(第十批)'
    notice = base + '202506/t20250601_123.html'
    link = base + '202506/P1234.docx'
    label = '国家药品监督管理局2025年第8号通告附件.docx'

    def page(self, title=None, link=None, label=None):
        title = title or self.title
        return (f'<title>{title}-陕西省药品监督管理局</title><body>{title}'
                '来源：国家药监局 现发布仿制药参比制剂目录（第十批）。特此通告。'
                f'附件：{self.heading} 国家药监局 2025年6月1日'
                f'<a href="{link or self.link}">{label or self.label}</a></body>')

    def document(self, heading=None, header='序号'):
        row = _tr(''.join(_tc(_p(v)) for v in
                          [header, '药品通用名称', '英文名', '规格', '持证商', '备注1', '备注2 ']))
        return _doc(_p('附件') + _p(heading or self.heading) +
                    _tbl(row + _tr(_tc(_p('10-1')) * 7)))

    def collect(self, pages=None, primary=None):
        from shaanxi import SITE
        self.calls = []
        source = {self.base: f'<a href="{self.notice}">{self.title}</a>',
                  self.base + 'index_1.html': '<body></body>',
                  self.notice: self.page(), self.link: self.document()}
        source.update(pages or {})

        def fetch(url, domains):
            self.assertEqual(domains, {SITE})
            self.calls.append(url)
            data = source[url]
            if isinstance(data, Exception):
                raise data
            return data.encode() if isinstance(data, str) else data
        return collect(primary or (lambda *_: b''), reprint_fetch=fetch)

    def test_national_block_does_not_promote_a_reprint(self):
        from evidence import DISCOVERY, MEDICAL
        from regulator import DOMAINS
        from shaanxi import SITE, SOURCE
        def denied(url, _):
            raise HTTPError(url, 412, '', {}, None)
        result = self.collect(primary=denied)
        self.assertEqual(result['roots']['NMPA']['reason'], '412')
        doc = result['attachment_review'][self.link]
        self.assertEqual(doc['status'], '仅表格线索')
        self.assertEqual(doc['sha256'], hashlib.sha256(self.document()).hexdigest())
        self.assertEqual(doc['source'], SOURCE)
        self.assertNotIn('approved', doc)
        self.assertNotIn(SITE, DISCOVERY | MEDICAL | DOMAINS)
        self.assertEqual(inspect_docx(self.link, lambda *_: self.fail())['status'], '附件待重查')
        self.assertEqual(self.calls, [self.base, self.base+'index_1.html', self.notice, self.link])

    def test_mismatched_release_and_unsafe_links_never_download(self):
        for page in (self.page(title=self.title + '（征求意见稿）'),
                     self.page(title=self.title.replace('第十批', '第九批')),
                     self.page().replace('来源：国家药监局', '来源：其他'),
                     self.page().replace('现发布', '拟发布'),
                     self.page().replace('国家药监局 2025', '国家药监局 2024'),
                     self.page().replace('特此通告', '已撤回'),
                     self.page(label='草案.docx'),
                     self.page(link='http://' + self.link[8:]),
                     self.page(link=self.link + '?other=1'),
                     self.page(link=self.link.replace('202506', '202507')),
                     self.page(link=self.link.replace('mpa.', 'other.')),
                     self.page(link=self.link[:-1], label=self.label[:-1]),
                     self.page().replace('</body>', f'<a href="{self.link}">草稿.docx</a></body>')):
            with self.subTest(page=page):
                self.assertEqual(self.collect({self.notice: page})['attachment_review'], {})
                self.assertEqual(len(self.calls), 3)

    def test_archive_conflict_blocks_the_otherwise_valid_link(self):
        for title in (self.title + '草案', self.title.replace('第十', '第八')):
            index = f'<a href="{self.notice}">{title}</a>'
            result = self.collect({self.base + 'index_1.html': index})
            self.assertEqual(result['attachment_review'], {})
            self.assertNotIn(self.notice, self.calls)

    def test_unconfirmed_bytes_fail_closed(self):
        for body in (self.document('其他文件'), self.document(header='机构'),
                     self.document(self.heading + '草案'), b'<html>denied</html>',
                     HTTPError(self.link, 302, '', {}, None)):
            with self.subTest(error=isinstance(body, Exception)):
                doc = self.collect({self.link: body})['attachment_review'][self.link]
                self.assertEqual(doc['status'], '附件待重查')
                self.assertNotIn('tables', doc)
                self.assertEqual('sha256' in doc, isinstance(body, bytes))

    def test_no_reprint_request_when_direct_attachment_found(self):
        def primary(url, domains):
            if url == ROOTS['CDE']:
                return f'<a href="/final">{self.title}</a>'.encode()
            if url.endswith('/final'):
                return '<a href="/good.docx">附件.docx</a>'.encode()
            if url.endswith('.docx'):
                return self.document()
            return b''
        self.assertEqual(len(self.collect(primary=primary)['attachment_review']), 1)
        self.assertEqual(self.calls, [])

    def test_masthead_is_not_authority_for_the_notice(self):
        def run(h, page=None):
            value = (page or self.page()).replace('<body>', f'<body><h1>{h}</h1>')
            return self.collect({self.notice: value})['attachment_review']
        self.assertIn(self.link, run('陕西省药品监督管理局'))
        self.assertIn(self.link, run('陕西省药品监督管理局 Shaanxi Medical Products Administration'))
        self.assertEqual(run('陕西省药品监督管理局 撤回'), {})
        self.assertEqual(run('撤回'), {})
        self.assertEqual(run(self.title.replace('十', '九')), {})
        bad = self.page().replace('<title>', '<title>无效</title><title>')
        self.assertEqual(run('陕西省药品监督管理局', bad), {})

    def test_ambiguous_reprints_do_not_trigger_download(self):
        for extra in ('(2025年第7号)', '仿制药参比制剂目录（第九批）',
                      '<a href="other.docx">附件</a>', '<a href="https://other.org/a.docx">附件</a>'):
            self.assertFalse(self.collect({self.notice: self.page().replace(
                '</body>', extra + '</body>')})['attachment_review'])
            self.assertNotIn(self.link, self.calls)
        missing = self.page().replace('国家药监局 2025年6月1日', '')
        self.assertFalse(self.collect({self.notice: missing})['attachment_review'])
        self.assertNotIn(self.link, self.calls)

    def test_conflicting_wrapped_heading_and_blank_table_are_rejected(self):
        row = _tr(''.join(_tc(_p(v)) for v in
                          ['序号', '药品通用名称', '英文名', '规格', '持证商', '备注1', '备注2']))
        header = _p('附件') + _sdt(_p(self.heading))
        table = _tbl(row + _tr(_tc(_p('示例')) * 7))
        for xml in (header + _sdt(_p('已撤回')) + table, table + header,
                    header + table + _sdt(_p('草案')), header + _tbl(row + _tr(_tc(_p('')) * 7))):
            result = self.collect({self.link: _doc(xml)})['attachment_review'][self.link]
            self.assertEqual(result['status'], '附件待重查')
            self.assertNotIn('tables', result)
        ok = self.collect({self.link: _doc(header + table)})
        self.assertEqual(ok['attachment_review'][self.link]['status'], '仅表格线索')

    def test_shared_download_is_blocked_for_every_owner(self):
        other = self.notice.replace('_123', '_124')
        index = ''.join(f'<a href="{u}">{self.title}</a>' for u in (self.notice, other))
        result = self.collect({self.base: index, other: self.page()})
        self.assertEqual(result['attachment_review'], {})
        self.assertTrue(all(n['blocked_notice'] for n in result['notices'].values()))
        self.assertNotIn(self.link, self.calls)

    def test_old_doc_and_policy_links_do_not_exhaust_budget(self):
        def primary(url, _):
            if url == ROOTS['CDE']:
                items = ''.join(f'<a href="/p{i}">参比制剂政策</a>' for i in range(6))
                return (items + f'<a href="/a">{self.title}</a>').encode()
            if url.endswith('/a'):
                return '<a href="/legacy.doc">附件.doc</a>'.encode()
            if url not in ROOTS.values():
                self.fail('unnecessary fetch')
            return b''
        result = self.collect(primary=primary)
        self.assertIn(self.link, result['attachment_review'])
        self.assertEqual(len(result['notices']), 2)

    def test_bounded_attempts_and_order_cover_both_listing_pages(self):
        pages = {}
        notices, links = [], []
        for i in range(9):
            n = self.notice.replace('_123', '_' + str(i))
            link = self.link.replace('1234', str(i))
            pages[n] = self.page(link=link)
            pages[link] = self.document()
            notices.append(n)
            links.append(link)
        pages[links[0]] = HTTPError(links[0], 403, '', {}, None)
        for u, rows in ((self.base, notices[:-1]), (self.base + 'index_1.html', notices[-1:])):
            pages[u] = ''.join(f'<a href="{n}">{self.title}</a>' for n in rows)
        result = self.collect(pages)
        self.assertEqual(len(result['notices']), 6)
        self.assertEqual(len(self.calls), 2 + 6 + 2)
        self.assertEqual(self.calls[-2:], [links[0], links[-1]])
        self.assertEqual(result['attachment_review'][links[0]]['status'], '附件待重查')
        self.assertEqual(result['attachment_review'][links[-1]]['status'], '仅表格线索')

    def test_denied_listing_is_not_empty_success(self):
        for code in (403, 412, 429):
            data = self.collect({self.base: HTTPError(self.base, code, '', {}, None)})
            self.assertEqual(self.calls, [self.base])
            self.assertEqual(data['roots']['陕西省药监局转载']['status'], '待重查')
            self.assertEqual(data['attachment_review'], {})

    def test_redirected_national_titles_remain_unverified_index_hints(self):
        ref = 'https://www.nmpa.gov.cn/xxgk/ggtg/ypggtg/ypqtggtg/123.html'
        index = f'<a href="{ref}">{self.title}</a>'
        result = self.collect({self.base: index})
        root = result['roots']['陕西省药监局转载']
        self.assertEqual(root['unverified_national_links'], {ref: self.title})
        self.assertNotIn(ref, self.calls)
        self.assertFalse(result['attachment_review'])
        bad = self.collect({self.base: index + f'<a href="{ref}">撤回</a>'})
        self.assertFalse(bad['roots']['陕西省药监局转载']['unverified_national_links'])

    def test_public_national_detail_failure_does_not_consume_docx_budget(self):
        ref = 'https://www.nmpa.gov.cn/xxgk/ggtg/ypggtg/ypqtggtg/20250601000000000.html'
        title = self.title + '(2025年第8号)'
        index = f'<a href="{ref}">{title}</a><a href="{self.notice}">{self.title}</a>'
        called = []
        def primary(url, _):
            if url in ROOTS.values():
                return b''
            called.append(url)
            raise HTTPError(url, 412, '', {}, None)
        data = self.collect({self.base: index}, primary)
        self.assertEqual(called, [ref])
        self.assertEqual(data['notices'][ref]['reason'], '412')
        self.assertEqual(list(data['attachment_review']), [self.link])

    def test_live_check_needs_a_complete_unbroken_chain(self):
        from collect_docx import verified
        result = self.collect()
        self.assertTrue(verified(result))
        self.assertFalse(verified(dict(result, attachment_review={})))
        self.assertFalse(verified(dict(result, roots={})))
        self.assertFalse(verified(dict(result, notices={})))
        for field in ('sha256', 'url', 'tables', 'notice_title', 'notice_url', 'status'):
            item = result['attachment_review'][self.link].copy()
            del item[field]
            self.assertFalse(verified(dict(result, attachment_review={self.link: item})))
        self.assertFalse(verified(self.collect({self.link: b'bad data'})))

    issuer = 'https://www.nmpa.gov.cn/xxgk/ggtg/ypggtg/ypqtggtg/20250601000000000.html'
    original = 'https://www.nmpa.gov.cn/directory/web/nmpa/images/1000.docx'
    center = 'https://www.ccfdie.org/zryyxxw/yaop/cfdatz/webinfo/2025/06/123.htm'
    numbered = title + '(2025年第8号)'

    def center_page(self):
        return (f'<title>{self.numbered}-</title><body>{self.numbered}'
                '现发布仿制药参比制剂目录（第十批）。特此通告。'
                f'附件：<a href="{self.original}">{self.heading}</a>'
                '国家药监局 2025年6月1日(摘自：国家药监局网站2025-06-02)</body>')

    def sources(self, pages=None, *, article=None):
        from shaanxi import CENTER, CENTER_LISTS
        self.reads = []
        feed = {self.base: f'<a href="{self.issuer}">{self.numbered}</a>'
                           f'<a href="{self.notice}">{self.title}</a>',
                self.base + 'index_1.html': '', self.notice: self.page(), self.link: self.document(),
                self.issuer: HTTPError(self.issuer, 412, '', {}, None) if article is None else article,
                **dict.fromkeys(CENTER_LISTS, ''),
                CENTER_LISTS[0]: f'<a href="{self.center}">{self.numbered}</a>',
                self.center: self.center_page(), self.original: self.document()}
        feed.update(pages or {})

        def fetch(url, allowed):
            self.reads.append(url)
            if url.startswith('https://' + CENTER + '/'):
                self.assertEqual(allowed, {CENTER})
            if url == self.original:
                self.assertEqual(allowed, {'www.nmpa.gov.cn'})
            row = feed.get(url, '') if url in ROOTS.values() else feed[url]
            if isinstance(row, Exception):
                raise row
            return row.encode() if isinstance(row, str) else row
        return collect(fetch, reprint_fetch=fetch, exchange_fetch=fetch)

    def test_provenance_and_issuer_file_requirements_are_distinct(self):
        from collect_docx import coverage, DIRECT, LINKED, LOCAL, verified
        from evidence import MEDICAL, DISCOVERY
        from shaanxi import CENTER
        self.assertNotIn(CENTER, MEDICAL | DISCOVERY)
        result = self.sources()
        self.assertEqual(coverage(result), {self.original: LINKED, self.link: LOCAL})
        self.assertTrue(verified(result, require_issuer_file=True))
        self.assertFalse(verified(result, require_direct=True))
        self.assertFalse(verified(self.collect(), require_issuer_file=True))
        article = f'<h1>{self.numbered}</h1><a href="{self.original}">{self.label}</a>'
        direct = self.sources(article=article)
        self.assertTrue(verified(direct, require_direct=True))
        self.assertEqual(coverage(direct)[self.original], DIRECT)
        self.assertNotIn(self.center, self.reads)

    def test_rejected_links_cannot_reenter_through_another_index(self):
        veto = f'<h1>{self.numbered}</h1><a href="{self.original}">草稿.docx</a>'
        self.sources(article=veto)
        self.assertNotIn(self.original, self.reads)
        other = 'https://www.cde.org.cn/another'
        self.sources({ROOTS['CDE']: f'<a href="{other}">{self.numbered}</a>', other: veto})
        self.assertNotIn(self.original, self.reads)
        self.assertIn(self.link, self.reads)

    def test_issuer_denial_is_respected_across_sources(self):
        for code in (401, 403, 429):
            result = self.sources(article=HTTPError(self.issuer, code, '', {'Retry-After': '99'}, None))
            self.assertNotIn(self.center, self.reads)
            self.assertNotIn(self.original, self.reads)
            self.assertEqual(list(result['attachment_review']), [self.link])

    def test_exchange_body_and_link_must_agree(self):
        page = self.center_page()
        for change in (page.replace('摘自：国家药监局网站', '未知'),
                       page.replace('2025年6月1日', '2025年2月30日'),
                       page.replace('特此通告', '征求意见'),
                       page.replace(self.heading, self.heading.replace('十', '九')),
                       page.replace('www.nmpa.gov.cn', 'not-approved.example'),
                       page.replace('images/', 'other/'),
                       page + f'<a href="{self.original}">附件</a>',
                       page + '<h1>征求意见稿</h1>'):
            self.sources({self.center: change})
            self.assertNotIn(self.original, self.reads)
            self.assertIn(self.link, self.reads)

    def test_conflicting_center_owners_block_download_before_first_request(self):
        from shaanxi import CENTER_LISTS
        other = self.center.replace('123', '456')
        self.sources({CENTER_LISTS[1]: f'<a href="{other}">{self.numbered}</a>',
                      other: self.center_page()})
        self.assertNotIn(self.original, self.reads)

    def test_issuer_download_failure_uses_one_slot_without_masking_failure(self):
        from collect_docx import verified
        from shaanxi import CENTER_LISTS
        other = self.center.replace('123', '456')
        second = self.original.replace('1000', '2000')
        result = self.sources({CENTER_LISTS[1]: f'<a href="{other}">{self.numbered}</a>',
                               other: self.center_page().replace(self.original, second),
                               self.original: HTTPError(self.original, 403, '', {}, None)})
        self.assertNotIn(second, self.reads)
        self.assertEqual(list(result['attachment_review']), [self.original, self.link])
        self.assertEqual(result['attachment_review'][self.original]['http_status'], 403)
        self.assertFalse(verified(result))
        self.assertLessEqual(len(result['notices']), 6)

    def test_live_check_needs_a_catalogue_and_matching_root(self):
        from collect_docx import verified
        result = self.sources()
        doc = result['attachment_review'][self.original]
        doc['tables'] = [[[dict(text='单格')]]]
        self.assertFalse(verified(result))
        result = self.sources()
        result['roots']['交流中心转载']['leads'][self.center] += '撤回'
        self.assertFalse(verified(result))
        result = self.sources()
        result['notices'][self.center]['attachments'][self.original] = '草稿.docx'
        self.assertFalse(verified(result))

    def test_pagination_follows_new_announcements_not_one_fixed_archive_page(self):
        from shaanxi import CENTER_LISTS
        other = self.center.replace('123', '456')
        alt = self.original.replace('1000', '2000')
        self.sources({CENTER_LISTS[2]: f'<a href="{other}">{self.numbered}</a>',
                      other: self.center_page().replace(self.original, alt),
                      alt: self.document()})
        self.assertIn(alt, self.reads)
        self.assertNotIn(CENTER_LISTS[3], self.reads)
        self.sources({CENTER_LISTS[1]: HTTPError(CENTER_LISTS[1], 403, '', {}, None)})
        self.assertNotIn(CENTER_LISTS[2], self.reads)
        self.assertEqual(len(CENTER_LISTS), 8)

    def test_primary_live_check_rejects_wrong_embedded_batch_and_duplicate_labels(self):
        from collect_docx import verified
        def run(body, suffix=''):
            def fetch(url, domains):
                if url == ROOTS['NMPA']:
                    return f'<a href="{self.issuer}">{self.numbered}</a>'.encode()
                if url == self.issuer:
                    return (f'<h1>{self.numbered}</h1>'
                            f'<a href="{self.original}">{self.label}</a>' + suffix).encode()
                if url == self.original:
                    return body
                return b''
            return collect(fetch, require_catalogue=True)
        self.assertTrue(verified(run(self.document()), require_direct=True))
        self.assertFalse(verified(run(self.document(heading=self.heading.replace('十', '九')))))
        self.assertFalse(run(self.document(), f'<a href="{self.original}">另一附件</a>')
                         ['attachment_review'])


    def test_index_gateway_errors_have_one_shared_retry_budget(self):
        from shaanxi import CENTER_LISTS, _center_index
        from unittest.mock import patch
        calls = []
        def transient(url, _):
            calls.append(url)
            if len(calls) in (1, 3, 4, 5):
                raise HTTPError(url, 502, '', {}, None)
            return b'<html></html>'
        with patch('shaanxi.time.sleep') as pause:
            root = _center_index(transient)
        self.assertEqual(calls, [CENTER_LISTS[0]] * 2 + [CENTER_LISTS[1]] * 2)
        self.assertEqual(pause.call_count, 2)
        self.assertEqual(root['pages'][0]['retries'], [dict(http_status=502, delay=2)])
        self.assertEqual(root['pages'][1]['reason'], '502')

    def test_index_recovers_without_retrying_restricted_or_deferred_responses(self):
        from shaanxi import _center_index
        from unittest.mock import patch
        for code, delay, expected in ((502, '3', [3, 4]), (503, '31', []), (503, 'later', []),
                                      (401, '', []), (403, '', []), (412, '', []), (429, '', [])):
            calls = []
            def fetch(url, _):
                calls.append(url)
                if len(calls) <= 2:
                    raise HTTPError(url, code, '', {'Retry-After': delay}, None)
                return ''.join(f'<a href="{self.center.replace("123", i)}">{self.numbered}</a>'
                               for i in ('124', '125')).encode()
            with patch('shaanxi.time.sleep') as pause:
                result = _center_index(fetch)
            self.assertEqual([args.args[0] for args in pause.call_args_list], expected)
            self.assertEqual(len(calls), len(expected) + 1)
            self.assertEqual(len(result['leads']), 2 if expected else 0)

    def test_primary_number_batch_and_shared_file_conflicts(self):
        from collect_docx import verified
        for label in (self.label.replace('8号', '9号'), '第十一批.docx'):
            notice = dict(consultation=False, title=self.numbered, attachments={self.original: label})
            self.assertFalse(inspect_notice_attachments({self.issuer: notice}, lambda *_: self.fail()))
        base = dict(consultation=False, title=self.numbered, attachments={self.original: self.label})
        second = self.issuer.replace('0601', '0602')
        self.assertFalse(inspect_notice_attachments({
            self.issuer: base, second: dict(base, title=self.numbered.replace('第十批', '第九批'))
        }, lambda *_: self.fail()))
        article = f'<h1>{self.numbered}</h1><a href="{self.original}">{self.label}</a>'
        data = self.sources(article=article)
        data['notices'][self.issuer]['attachments'][self.original] = self.label.replace('8号', '9号')
        self.assertFalse(verified(data, require_direct=True))

    def test_denied_detail_host_does_not_exhaust_global_budget(self):
        calls = []
        def fetch(url, _):
            if url == ROOTS['NMPA']:
                return ''.join(f'<a href="/detail/{n}">{self.numbered}</a>' for n in range(8)).encode()
            if url in ROOTS.values():
                return b''
            calls.append(url)
            raise HTTPError(url, 412, '', {}, None)
        data = self.collect(primary=fetch)
        self.assertEqual(calls, ['https://www.nmpa.gov.cn/detail/0'])
        self.assertIn(self.link, data['attachment_review'])
        self.assertEqual(len(data['notices']), 2)

    def recent(self, extra='', change=lambda page: page):
        from current_docx import LIST, INDEX, locate
        ref = LIST + '202506/t20250611_123.html'
        hint = 'https://gmphot.com/regulations/123'
        link = self.original.replace('1000.', '1234567890123456789.')
        article = f'<a href="{self.issuer}">官方页面</a>'
        official = f'<a href="{link}">官方原档 ↗</a>'
        heading = self.heading.removeprefix("化学")
        html = (f'<title>{self.numbered} · 法规库 · GMPHOT</title><body><h1>{self.numbered}</h1>'
                f'发布时间：2025-06-01 {self.label} 现发布{heading}。特此通告。'
                f'附件：{heading} 国家药监局 2025年6月1日 {article}{official}'
                f'{article}{official}{extra}</body>')
        pages = {LIST: f'<a href="{ref}">{self.numbered}</a>',
                 INDEX: f'<a href="{hint}">{self.numbered}</a>', hint: change(html)}
        return locate(lambda url, _: pages[url].encode(), {'unverified_national_links': {}}, set())

    def test_locator_deduplicates_identical_targets_only(self):
        root, detail = self.recent()
        self.assertTrue(detail['blocked_notice'])
        self.assertEqual(root['file_links'], 2)
        self.assertEqual(root['file_targets'], 1)
        self.assertTrue(root['file'].startswith('https://www.nmpa.gov.cn/'))
        self.assertFalse(root['verified'])
        for extra in ('<a href="' + root['file'].replace('1234', '4321') + '">官方原档</a>',
                      '<a href="' + self.issuer.replace('0601', '0602') + '">官方页面</a>',
                      '<a href="' + root['file'] + '">征求意见稿</a>',
                      '<a href="' + root['file'] + '">2025年第9号附件</a>'):
            self.assertNotIn('file', self.recent(extra)[0])
        for old, new in (('www.nmpa.gov.cn', 'example.org'), ('官方原档', '本站副本'),
                         ('特此通告', '已撤回'), ('发布时间：2025', '发布时间：2024'),
                         ('2025年6月1日', '2025年6月31日')):
            self.assertNotIn('file', self.recent(change=lambda s: s.replace(old, new))[0])

    def test_external_observation_never_satisfies_the_national_gate(self):
        from current_docx import inspect_candidate
        from collect_docx import verified, summary
        pending, detail = self.recent()
        inspect_candidate(pending, lambda *_: self.document(self.heading.removeprefix("化学")))
        data = self.collect()
        data['roots']['近期候选'] = pending
        data['notices'][detail['url']] = detail
        self.assertTrue(verified(data))
        self.assertFalse(verified(data, require_issuer_file=True))
        self.assertFalse(verified(data, require_direct=True))
        self.assertFalse(summary(data)['complete_inventory'])
        pending['observation']['url'] = self.link
        self.assertFalse(verified(data))


if __name__ == '__main__':
    unittest.main()
