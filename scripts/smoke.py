from playwright.sync_api import sync_playwright
from pathlib import Path
with sync_playwright() as p:
 b=p.chromium.launch(executable_path='/usr/bin/chromium' if Path('/usr/bin/chromium').exists() else None)
 for w in (390,1440):
  page=b.new_page(color_scheme='dark' if w==390 else 'light',viewport={'width':w,'height':850})
  page.route("http://localhost/**",lambda route:route.fulfill(path=Path(route.request.url.split("/")[-1]).name))
  page.set_default_timeout(3500)
  errors=[]
  page.on('pageerror',lambda e:errors.append(str(e)))
  for name,queries in [('drug',[('Prograf','他克莫司'),('Aristada','阿立哌唑月桂酰'),('拉坦噻吗','拉坦前列素'),('Journavx','Suzetrigine')]),('tools',[('护目镜','带侧护的防护眼镜'),('AX3000T','双频 Wi-Fi 6')])]:
   page.goto('http://localhost/index.html')
   page.click(f'a[href="{name}.html"]')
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
