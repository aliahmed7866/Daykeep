"""Real mobile Python bridge + exact native-mode UI in Chromium; not Android hardware."""
import os,sys,json,tempfile,threading,http.server,functools
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from daykeep import mobile
from playwright.sync_api import sync_playwright,expect
root=Path(__file__).resolve().parents[1]
class Quiet(http.server.SimpleHTTPRequestHandler):
 def log_message(self,*args): pass
with tempfile.TemporaryDirectory() as data:
 mobile.initialize(data)
 server=http.server.ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Quiet,directory=str(root/'daykeep')))
 thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
 try:
  with sync_playwright() as p:
   browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH'),args=['--no-sandbox','--disable-dev-shm-usage'])
   page=browser.new_page(viewport={'width':432,'height':768},device_scale_factor=2.5);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
   page.expose_function('dispatchToPython',lambda method,path,body:mobile.dispatch(method,path,body))
   page.add_init_script('''window.DaykeepNative={request:(id,m,p,b)=>window.dispatchToPython(m,p,b).then(v=>window.DaykeepNativeResult(id,v)),nativeStatus:()=>JSON.stringify({notifications_enabled:false,version:'1.4.0'}),exportFile:p=>window.lastExport=p,requestNotifications(){},openExternal(){}};''')
   page.goto(f'http://127.0.0.1:{server.server_port}/static/index.html')
   expect(page.locator('[data-action=add-item]').first).to_be_visible();page.locator('[data-action=add-item]').first.click()
   page.locator('[name=title]').fill('Return the sample headphones');page.get_by_role('button',name='Tomorrow',exact=True).click();page.get_by_role('button',name='Save reminder',exact=True).click()
   expect(page.get_by_role('button',name='Later',exact=True)).to_be_visible();page.get_by_role('button',name='Later',exact=True).click();expect(page.locator('#dialog')).not_to_be_visible();page.reload();expect(page.get_by_role('button',name='Return the sample headphones',exact=True)).to_be_visible()
   shots=os.getenv('SCREENSHOTS_DIR')
   if shots:
    Path(shots).mkdir(parents=True,exist_ok=True);page.screenshot(path=str(Path(shots)/'01-today-browser-draft.png'))
   page.get_by_role('button',name='Settings',exact=True).last.click()
   page.get_by_role('button',name='Help & getting started',exact=True).click();expect(page.locator('#dialog')).to_contain_text('Restoring replaces current records')
   assert page.evaluate('DaykeepNativeBack()') is True;expect(page.locator('#dialog')).not_to_be_visible()
   page.get_by_role('button',name='Privacy policy',exact=True).click();expect(page.locator('#dialog')).to_contain_text('per-installation identifiers');expect(page.locator('#dialog')).to_contain_text('totastudiosupport@gmail.com')
   page.evaluate('DaykeepNativeBack()');page.get_by_role('link',name='Save full backup',exact=True).click();assert page.evaluate('lastExport')=='/api/backup'
   for width in [320,390,800]:
    page.set_viewport_size({'width':width,'height':640});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
   if shots:
    page.set_viewport_size({'width':432,'height':768});page.screenshot(path=str(Path(shots)/'02-settings-browser-draft.png'))
   assert not errors,errors;browser.close()
   print('PASS native-mode UI + real Python bridge: create reminder, next-day shortcut, save/reload, help, privacy, Back, backup dispatch and 320/390/800px layout. Android picker/notifications not exercised.')
 finally:server.shutdown();server.server_close()
