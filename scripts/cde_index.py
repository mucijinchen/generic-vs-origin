"""Discover public CDE detail links only. No credentials, detail or DOCX fetches here."""
import ipaddress
import re
import socket
from urllib.parse import parse_qsl, urljoin, urlsplit

from evidence import host

SITE = 'www.cde.org.cn'
SECTION = 'https://www.cde.org.cn/yzxpj/index'
RESULTS = 'https://www.cde.org.cn/yzxpj/fullsearchpage'
QUERIES = ('关于发布仿制药参比制剂目录', '关于发布化学仿制药参比制剂目录')
DETAIL = re.compile(r'https://www[.]cde[.]org[.]cn/yzxpj/news/viewInfoCommon/[a-fA-F0-9]{32}')


def index_links(rows):
    leads, blocked = {}, set()
    for href, title in rows:
        if not href or not title:
            continue
        try:
            url = urljoin(RESULTS, href)
            host(url, {SITE})
        except ValueError:
            continue
        if not DETAIL.fullmatch(url):
            continue
        if len(title) > 280:
            blocked.add(url)
            continue
        if leads.setdefault(url, title) != title:
            blocked.add(url)
    return leads, sorted(blocked)


def _allow(url, method, kind, payload=''):
    try:
        host(url, {SITE})
    except ValueError:
        return False
    u = urlsplit(url)
    if kind == 'document' and method == 'GET':
        return url in (SECTION, RESULTS)
    path = u.path.lower()
    if any(token in path for token in ('/att/', '/viewinfocommon/', 'download', '%', '..')):
        return False
    if kind in ('stylesheet', 'script'):
        return method == 'GET' and path.endswith(('.css', '.js'))
    if kind == 'document':
        if url != RESULTS or method != 'POST':
            return False
    elif (kind not in ('xhr', 'fetch') or method not in ('GET', 'POST')
          or not path.startswith('/yzxpj/') or '.' in path
          or ('search' not in path and 'list' not in path)):
        return False
    # Only allow a search request that carries the exact public topic.
    query = u.query + '&' + (payload or '')
    return len(query) <= 4096 and any(v in QUERIES for _, v in parse_qsl(query))


def _read_index(chrome, browser_error):
    browser = chrome.launch(channel='chrome', headless=True, chromium_sandbox=True)
    try:
        context = browser.new_context(accept_downloads=False, service_workers='block')
        context.set_default_timeout(12000)
        budget, remaining = 90, 20_000_000

        def limit(route):
            nonlocal budget, remaining
            req = route.request
            if budget <= 0 or remaining <= 0 or not _allow(
                    req.url, req.method, req.resource_type, req.post_data):
                return route.abort()
            budget -= 1
            try:
                response = route.fetch(max_redirects=0, timeout=10000)
                remaining -= len(response.body())
                if response.status != 200 or response.url != req.url or remaining < 0:
                    return route.abort()
                return route.fulfill(response=response)
            except browser_error:
                return route.abort()

        context.route('**/*', limit)
        context.route_web_socket('**/*', lambda ws: ws.close())
        page = context.new_page()
        response = page.goto(SECTION, wait_until='domcontentloaded')
        if page.url != SECTION or response is None or response.status != 200:
            raise ValueError('unexpected CDE index')
        rows = []
        for query in QUERIES:
            try:
                page.locator('#keywordSearch').fill(query)
                with context.expect_page() as opened:
                    page.locator('#searchBtn').click()
                result = opened.value
                result.wait_for_url(RESULTS, wait_until='domcontentloaded')
                result.locator('table a[href]:visible, :text-is("暂无数据"):visible').first.wait_for()
                if result.url != RESULTS or result.locator('#searchTitle').input_value() != query:
                    raise ValueError('unexpected search result')
                rows.extend(result.locator('table a[href]:visible').evaluate_all(
                    '(a) => a.slice(0, 10).map(e => [e.href, e.innerText.trim()])'))
                result.close()
            except (browser_error, ValueError):
                if rows:
                    return rows, '部分检索待重查'
                raise
        return rows, None
    finally:
        browser.close()


def search():
    record = dict(url=SECTION, queries=list(QUERIES), leads={}, status='待重查')
    try:
        addresses = socket.getaddrinfo(SITE, 443, type=socket.SOCK_STREAM)
        if not addresses or not all(ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise ValueError('non-public address')
        from playwright.sync_api import sync_playwright, Error
    except (ImportError, OSError, ValueError) as exc:
        return dict(record, reason=type(exc).__name__)
    try:
        with sync_playwright() as engine:
            rows, warning = _read_index(engine.chromium, Error)
        leads, blocked = index_links(rows)
        return dict(record, status='可提取线索' if leads else '未取得可解析正文',
                    leads=leads, blocked=blocked, warning=warning)
    except (Error, OSError, ValueError, RuntimeError) as exc:
        return dict(record, reason=type(exc).__name__)
