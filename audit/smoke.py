from playwright.sync_api import sync_playwright
from pathlib import Path
with sync_playwright() as p:
 b=p.chromium.launch(executable_path='/usr/bin/chromium')
 for w in (390,1440):
  page=b.new_page(viewport={'width':w,'height':850})
  page.route("http://localhost/**",lambda route:route.fulfill(path=Path(route.request.url.split("/")[-1]).name))
  page.set_default_timeout(3500)
  errors=[]
  page.on('pageerror',lambda e:errors.append(str(e)))
  for name,queries in [('drug',[('Adlarity','多奈哌齐透皮贴剂'),('Aristada','阿立哌唑月桂酰'),('拉坦噻吗','适利加'),('Journavx','Suzetrigine')]),('tools',[('护目镜','防冲击眼镜'),('尼龙壁虎','塑料胀塞')])]:
   page.goto('http://localhost/index.html')
   page.click(f'a[href="{name}.html"]')
   for q,expected in queries:
    page.fill('#q',q)
    page.wait_for_function('s=>document.querySelector("#list").innerText.includes(s)',arg=expected)
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
   page.fill('#q','nomatchxyz')
   page.wait_for_selector('.empty')
   page.click('#clear')
   page.wait_for_selector('article')
   page.locator('#chips .chip').nth(1).click()
   assert page.locator('article').count()
   assert not errors,errors
   print(w,name,'OK')
 b.close()
