import shutil
import os
from playwright.sync_api import sync_playwright
from pathlib import Path
with sync_playwright() as p:
 webkit=os.environ.get('CATALOG_WEBKIT')=='1'
 b=p.webkit.launch() if webkit else p.chromium.launch(executable_path=shutil.which('google-chrome') or shutil.which('chromium'))
 for w in ((375,390,430) if webkit else (390,1440)):
  page=b.new_page(color_scheme='dark' if w<=430 else 'light',viewport={'width':w,'height':850},**({'is_mobile':True,'has_touch':True,'device_scale_factor':3} if webkit else {}))
  page.route("http://localhost/**",lambda route:route.fulfill(path=Path(route.request.url.split("/")[-1]).name))
  page.set_default_timeout(3500)
  errors=[]
  page.on('pageerror',lambda e:errors.append(str(e)))
  for name,queries in [('drug',[('H20243410','金圃汀'),('SJ20260022','泰适卓'),('Adlarity','停止销售清单'),('Feburic','Adenuric'),('H20244251','帝乐通'),('江西施美','施达津'),('可申达','非奈利酮'),('Prograf','他克莫司'),('Aristada','阿立哌唑月桂酰'),('拉坦噻吗','拉坦前列素'),('Journavx','Suzetrigine')]),('tools',[('XMTYY03FMG','智能投影机'),('FR-301','电动吸锡器'),('MJDDLSD003QW','电动精密螺丝刀'),('MJCQB06QW','轮胎充气泵'),('护目镜','带侧护的防护眼镜'),('AX3000T','双频 Wi-Fi 6')])]:
   page.goto('http://localhost/index.html')
   page.click(f'a[href="{name}.html"]')
   if name=='drug': queries.extend([('Duodart','西班牙'),('坦索罗辛度他雄胺','Jalyn'),('度他雄胺坦索罗辛','Duodart'),('Adalat Oros','缓释片'),('Effexor XR','缓释胶囊')])
   if name=='drug' and page.evaluate("JSON.parse(document.querySelector('#DATA').textContent).drugs.some(x=>x.id==='cn_ciclo_eye')") and ('HJ20220043','Santen Oy') not in queries: queries.append(('HJ20220043','Santen Oy'))
   if name=='drug' and page.evaluate("JSON.parse(document.querySelector('#DATA').textContent).drugs.some(x=>x.id==='cn_ypsw26_154')"):
    queries.append(('HJ20260028','洛替拉纳滴眼液'))
   rows=page.evaluate("() => { const d=JSON.parse(document.querySelector('#DATA').textContent); return d.drugs||d.items }")
   ids={r['id'] for r in rows}
   if 'eu_secukinumab' in ids:queries.append(('Cosentyx','皮下注射用粉末'))
   if 'eu_ustekinumab' in ids:queries.append(('Stelara','静脉输注用浓缩液'))
   if any(r.get('eu_biosimilar')=='Benepali' for r in rows):queries.append(('Benepali','Enbrel'))
   if any('Mitutoyo 500-196-32' in r.get('bar',[]) for r in rows):queries.append(('500-196-32','±0.02mm'))
   for q,expected in queries:
    print(q,flush=True)
    page.fill('#q',q)
    page.wait_for_function('s=>document.querySelector("#list").innerText.includes(s)',arg=expected)
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
   page.fill('#q','nomatchxyz')
   page.wait_for_selector('.empty')
   page.click('#clear')
   page.wait_for_selector('article')
   before=page.locator('article').count()
   page.click('#more')
   assert page.locator('article').count()>before
   assert page.locator('#chips .chip').count()==1+page.evaluate("new Set((JSON.parse(document.querySelector('#DATA').textContent).drugs||JSON.parse(document.querySelector('#DATA').textContent).items).map(x=>x.category)).size")
   page.evaluate("window.scrollTo(0,0)")
   page.wait_for_function("scrollY===0")
   # Header stays aligned with cards while the page scrolls; category rail remains usable.
   geometry="""() => {
    const bar=document.querySelector('#sbar'), box=document.querySelector('.searchbox'),
      card=document.querySelector('article'), chips=document.querySelector('#chips');
    return {top:bar.getBoundingClientRect().top, left:box.getBoundingClientRect().left,
      right:box.getBoundingClientRect().right, cardLeft:card.getBoundingClientRect().left,
      cardRight:card.getBoundingClientRect().right, scroll:scrollY,
      overflow:document.documentElement.scrollWidth>innerWidth,
      rail:chips.scrollWidth>chips.clientWidth};
   }"""
   assert page.evaluate("getComputedStyle(document.querySelector('#sbar')).marginLeft==='0px'")
   initial=page.evaluate(geometry)
   assert abs(initial['left']-initial['cardLeft'])<1 and abs(initial['right']-initial['cardRight'])<1,initial
   for y in (500,1100,650):
    page.evaluate("(y)=>window.scrollTo(0,y)",y)
    page.wait_for_function("y=>Math.abs(scrollY-y)<2",arg=y)
    g=page.evaluate(geometry)
    assert abs(g['top'])<2 and abs(g['left']-initial['left'])<1 and abs(g['right']-initial['right'])<1 and not g['overflow'],g
   if w<=430:
    assert page.evaluate(geometry)['rail']
    page.evaluate("document.querySelector('#chips').scrollLeft=180")
    page.wait_for_function("document.querySelector('#chips').scrollLeft>0")
    x=page.evaluate("document.querySelector('#chips').scrollLeft")
    page.evaluate("window.scrollTo(0,900)")
    page.wait_for_function("Math.abs(scrollY-900)<2")
    assert abs(page.evaluate("document.querySelector('#chips').scrollLeft")-x)<2
   page.evaluate("window.scrollTo(0,0)")
   page.wait_for_function("scrollY===0")
   page.evaluate("document.querySelector('#chips').scrollLeft=0")
   page.locator('#chips .chip').nth(1).click()
   assert page.locator('article').count()
   assert not errors,errors
   print('WebKit' if webkit else 'Chromium',w,name,'OK',flush=True)
 b.close()
