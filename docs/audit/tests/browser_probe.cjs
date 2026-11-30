/* Render only synthetic Jinja fixtures, then inspect them in a fresh headless browser.
   Requires Playwright, Chrome and public copies of the pinned UI assets. */
const fs = require('node:fs');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const { chromium } = require('playwright');
const repo = path.resolve(__dirname, '../../..');
const renderer = String.raw`
import json, sys
from pathlib import Path
from flask import Flask, render_template
repo = Path(sys.argv[1])
app = Flask("fixture", template_folder=str(repo/"templates"), static_folder=str(repo/"static"))
account = dict(id="local-fixture", custom_name="Example office", account_id="example", client_id="example", client_secret="masked", enabled=True, last_successful_run=None)
kwargs = dict(csrf_token="fixture", status=dict(scheduler_active=True,is_running=False,next_run_time="2026-12-01T13:00:00-08:00",last_run=None), accounts=[account,dict(account,id="second",custom_name="Second office")], settings=dict(base_archive_path="fixture",log_path="logs",run_time="13:00"), enabled_count=2,total_count=2,archive_stats=dict(total_files=0,total_size_human="0 B",date_folders=0),today="2026-11-30",yesterday="2026-11-29")
with app.test_request_context("/"):
    print(json.dumps({name:render_template(name+".html",**kwargs) for name in ("login","setup","dashboard","accounts","settings","stats","logs","manual_run")}))
`;
const origin = 'https://audit.invalid';
const versions = {
  'bootstrap@5.3.3/dist/css/bootstrap.min.css':'text/css',
  'bootstrap@5.3.3/dist/js/bootstrap.bundle.min.js':'text/javascript',
  'bootstrap-icons@1.11.3/font/bootstrap-icons.min.css':'text/css',
  'bootstrap-icons@1.11.3/font/fonts/bootstrap-icons.woff2':'font/woff2',
  'chart.js@4.4.7/dist/chart.umd.min.js':'text/javascript',
  'axe-core@4.10.3/axe.min.js':'text/javascript',
};
async function main() {
  const rendered = spawnSync('python',['-I','-B','-c',renderer,repo],{encoding:'utf8'});
  if (rendered.status !== 0) throw new Error(rendered.stderr);
  const pages = JSON.parse(rendered.stdout);
  const assets = new Map();
  for (const [name,type] of Object.entries(versions)) {
    const response = await fetch('https://cdn.jsdelivr.net/npm/'+name,{signal:AbortSignal.timeout(15000)});
    if (!response.ok) throw new Error('Pinned test asset unavailable: '+name+' '+response.status);
    assets.set('/npm/'+name,{contentType:type,body:Buffer.from(await response.arrayBuffer())});
  }
  const browser = await chromium.launch({executablePath:process.env.AUDIT_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,args:['--disable-background-networking']});
  try {
    const ctx = await browser.newContext({viewport:{width:1280,height:800},serviceWorkers:'block'});
    const pg = await ctx.newPage();
    pg.setDefaultTimeout(6000);
    await pg.route('**/*',async route=>{
      const u=new URL(route.request().url());
      if (u.host==='cdn.jsdelivr.net' && assets.has(u.pathname)) return route.fulfill({...assets.get(u.pathname),headers:{'Access-Control-Allow-Origin':'*'}});
      if (u.origin!==origin) return route.abort();
      if (pages[u.pathname.slice(1)]) return route.fulfill({contentType:'text/html',body:pages[u.pathname.slice(1)]});
      const local={'/static/css/style.css':'text/css','/static/js/app.js':'application/javascript'};
      if (local[u.pathname]) return route.fulfill({contentType:local[u.pathname],body:fs.readFileSync(path.join(repo,u.pathname.slice(1)))});
      let value = [];
      if(u.pathname==='/api/status')value={is_running:false,last_run:null};
      if(u.pathname.includes('/summary'))value={total_meetings:0,total_duration_minutes:0,total_downloaded:0,total_file_size:0,active_accounts:2};
      if(u.pathname.startsWith('/api/logs'))value={content:null};
      if(u.pathname==='/api/accounts/local-fixture')value={id:'local-fixture',custom_name:'Example office',account_id:'example',client_id:'example'};
      return route.fulfill({contentType:'application/json',body:JSON.stringify(value)});
    });
    console.log(JSON.stringify({browser:browser.version(),playwright:require('playwright/package.json').version,axe:'4.10.3'}));
    async function audit(name) {
      await pg.addScriptTag({content:assets.get('/npm/axe-core@4.10.3/axe.min.js').body.toString()});
      const result=await pg.evaluate(async()=>await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa']}}));
      console.log(JSON.stringify({view:name,violations:result.violations.map(v=>[v.id,v.nodes.map(n=>n.target)]),incomplete:result.incomplete.length,passes:result.passes.length}));
    }
    for (const name of Object.keys(pages)) {
      await pg.goto(origin+'/'+name);
      await pg.evaluate(()=>document.fonts.ready);
      await audit(name);
      await pg.setViewportSize({width:320,height:640});
      await pg.waitForTimeout(750); // Allow Chart.js and the responsive navbar to settle.
      console.log(JSON.stringify({view:name,...await pg.evaluate(()=>({
        document_width_at_320:document.documentElement.scrollWidth,
        overflowing_sections:[...document.querySelectorAll('.card,.row,canvas,main')].filter(
          e=>e.getBoundingClientRect().right>321).map(e=>e.id||e.className).slice(0,6)
      }))}));
      await pg.setViewportSize({width:1280,height:800});
      if (name==='accounts') {
        for (const action of ['Add Account','Edit Example office','Delete Example office']) {
          await pg.goto(origin+'/'+name);
          const opener=action==='Add Account'
            ? pg.locator('button[data-bs-target="#accountModal"]').first()
            : pg.locator('button[aria-label="'+action+'"]').first();
          await opener.focus();
          await opener.press('Enter');
          await pg.waitForFunction(()=>document.activeElement.closest('.modal.show'),null,{timeout:4000});
          await audit('accounts/'+action.split(' ')[0]+' dialog');
          await pg.locator('.modal.show').focus();
          await pg.evaluate(()=>document.querySelector('.modal.show').addEventListener(
            'hidden.bs.modal',()=>{window.auditHidden=true;},{once:true}));
          await pg.keyboard.press('Escape');
          let closed=true;
          try { await pg.waitForFunction(()=>window.auditHidden===true,null,{timeout:4000}); }
          catch { closed=false; }
          console.log(JSON.stringify({action:action.split(' ')[0],escape_closed:closed,restores_opener:await opener.evaluate(el=>el===document.activeElement)}));
        }
      }
      if (name==='manual_run') {
        await pg.locator('.account-checkbox').last().uncheck();
        pg.on('dialog',d=>d.accept());
        const outgoing=pg.waitForRequest(r=>r.url().endsWith('/api/manual-run'));
        await pg.locator('#startBtn').click();
        const request=await outgoing;
        console.log(JSON.stringify({unchecked_subset_explicitly_sent:Array.isArray(request.postDataJSON().account_ids)}));
      }
    }
  } finally { await browser.close(); }
}
main().catch(err=>{console.error(err.message);process.exitCode=1;});
