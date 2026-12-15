import shutil
from playwright.sync_api import sync_playwright
from pathlib import Path
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=shutil.which('google-chrome') or shutil.which('chromium'))
 for w in (390,1440):
  page=b.new_page(color_scheme='dark' if w==390 else 'light',viewport={'width':w,'height':850})
  page.route("http://localhost/**",lambda route:route.fulfill(path=Path(route.request.url.split("/")[-1]).name))
  page.set_default_timeout(3500)
  errors=[]
  page.on('pageerror',lambda e:errors.append(str(e)))
  for name,queries in [('drug',[('H20243410','金圃汀'),('SJ20260022','泰适卓'),('Adlarity','停止销售清单'),('Feburic','Adenuric'),('H20244251','帝乐通'),('江西施美','施达津'),('可申达','非奈利酮'),('Prograf','他克莫司'),('Aristada','阿立哌唑月桂酰'),('拉坦噻吗','拉坦前列素'),('Journavx','Suzetrigine')]),('tools',[('XMTYY03FMG','智能投影机'),('FR-301','电动吸锡器'),('MJDDLSD003QW','电动精密螺丝刀'),('MJCQB06QW','轮胎充气泵'),('护目镜','带侧护的防护眼镜'),('AX3000T','双频 Wi-Fi 6')])]:
   page.goto('http://localhost/index.html')
   page.click(f'a[href="{name}.html"]')
   if name=='drug' and page.evaluate("JSON.parse(document.querySelector('#DATA').textContent).drugs.some(x=>x.id==='cn_ciclo_eye')") and ('HJ20220043','Santen Oy') not in queries: queries.append(('HJ20220043','Santen Oy'))
   if name=='drug' and page.evaluate("JSON.parse(document.querySelector('#DATA').textContent).drugs.some(x=>x.id==='cn_ypsw26_154')"):
    queries.append(('HJ20260028','洛替拉纳滴眼液'))
   ids=page.evaluate("Object.keys(JSON.parse(document.querySelector('#DATA').textContent)).length && Array.from((JSON.parse(document.querySelector('#DATA').textContent).drugs||JSON.parse(document.querySelector('#DATA').textContent).items),x=>x.id)")
   if 'eu_secukinumab' in ids:queries.append(('Cosentyx','皮下注射用粉末'))
   if 'eu_ustekinumab' in ids:queries.append(('Stelara','静脉输注用浓缩液'))
   if name=='drug' and page.evaluate("JSON.parse(document.querySelector('#DATA').textContent).drugs.some(x=>x.eu_biosimilar==='Benepali')"):queries.append(('Benepali','Enbrel'))
   if name=='tools' and page.evaluate("JSON.parse(document.querySelector('#DATA').textContent).items.some(x=>x.bar.includes('Mitutoyo 500-196-32'))"):queries.append(('500-196-32','±0.02mm'))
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
   page.locator('#chips .chip').nth(1).click()
   assert page.locator('article').count()
   assert not errors,errors
   print(w,name,'OK')
 b.close()
