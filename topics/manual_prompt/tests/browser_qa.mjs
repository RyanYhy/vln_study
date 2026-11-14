// Uses the already-installed Chrome via CDP pipes; no browser packages or downloads.
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';
const base = process.argv[2] || 'http://localhost:8765';
const output = process.argv[3] || '/tmp/vln_browser_qa';
fs.mkdirSync(output, { recursive: true });
const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'vln-chrome-'));
const chrome = spawn('/usr/bin/google-chrome', ['--headless=new', '--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage', '--no-first-run', '--no-default-browser-check', '--remote-debugging-pipe', `--user-data-dir=${profile}`, 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe', 'pipe', 'pipe'] });
let buffer = '', sequence = 0, session, logs = '', networkErrors = [];
const pending = new Map();
chrome.stderr.on('data', data => { logs = (logs + data).slice(-4000); });
chrome.stdio[4].on('data', data => {
  buffer += data.toString();
  let boundary;
  while ((boundary = buffer.indexOf('\0')) >= 0) {
    const value = JSON.parse(buffer.slice(0, boundary)); buffer = buffer.slice(boundary + 1);
    if (value.id && pending.has(value.id)) { const p = pending.get(value.id); pending.delete(value.id); clearTimeout(p.timeout); value.error ? p.reject(new Error(JSON.stringify(value.error))) : p.resolve(value.result); }
    if (value.method === 'Runtime.exceptionThrown') networkErrors.push(value.params.exceptionDetails.text + ': ' + (value.params.exceptionDetails.exception?.description || ''));
    if (value.method === 'Network.loadingFailed' && !value.params.canceled) networkErrors.push(value.params.errorText);
  }
});
function send(method, params = {}, sessionId = session) {
  const id = ++sequence;
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(() => { pending.delete(id); reject(new Error(`CDP timeout ${method}\n${logs}`)); }, 20000);
    pending.set(id, { resolve, reject, timeout });
    chrome.stdio[3].write(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }) + '\0');
  });
}
async function evaluate(expression) {
  const result = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
  if (result.exceptionDetails) throw new Error(JSON.stringify(result.exceptionDetails));
  return result.result.value;
}
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
async function wait(expression) { for (let i = 0; i < 100; i++) { if (await evaluate(expression)) return; await sleep(100); } throw new Error('Wait failed: ' + expression); }
async function screenshot(name) { const result = await send('Page.captureScreenshot', { format: 'png' }); fs.writeFileSync(path.join(output, name), Buffer.from(result.data, 'base64')); }
try {
  const runRoot=process.argv[4];assert.ok(runRoot,'Pass an explicit fake-HTTP engineering run folder');
  const meta=JSON.parse(fs.readFileSync(path.join(runRoot,'meta.json')));
  assert.equal(meta.api_model,'fake-offline');assert.equal(meta.api_url,'http://unused');
  const start=meta.replay.start_step,manualStop=process.argv.includes('--manual-stop');
  const target=await send('Target.createTarget',{url:'about:blank'},null);
  session=(await send('Target.attachToTarget',{targetId:target.targetId,flatten:true},null)).sessionId;
  await send('Page.enable');await send('Runtime.enable');await send('Network.enable');
  await send('Emulation.setDeviceMetricsOverride',{width:1440,height:960,deviceScaleFactor:1,mobile:false});
  await send('Page.navigate',{url:base});
  await wait("document.querySelectorAll('#plugins fieldset').length===3 && !document.querySelector('#submit').disabled");
  await wait("document.querySelector('#image').naturalWidth>0");
  assert.equal(await evaluate("document.querySelectorAll('#decision-mode,#comparison-panel,#execute-direct,#candidate-label,textarea[aria-label=\"System prompt（可选）\"]').length"),0);
  assert.ok((await evaluate("document.querySelector('#position').textContent")).includes('step '+start+' '));
  assert.ok((await evaluate("document.querySelector('#replay-status').textContent")).includes('已核对'));
  assert.equal(fs.existsSync(path.join(runRoot,'web/qa_payloads.json')),false,'replay prefix must not request API');
  await screenshot('simple-initial.png');
  const body=`Browser edited full body.
Instruction: {{instruction}}
Step: {{step}}
Action History: ["TURN_RIGHT"]`;
  async function set(label,value){await evaluate(`(()=>{const field=document.querySelector('textarea[aria-label='+${JSON.stringify(JSON.stringify(label))}+']');field.value=${JSON.stringify(value)};field.dispatchEvent(new Event('input',{bubbles:true}));})()`);}
  await set('本轮 instruction','Follow the corridor and stop beside the doorway.');
  await set('完整正文（包含动作历史）',body);
  const episode=fs.readdirSync(path.join(runRoot,'episodes'))[0],folder=path.join(runRoot,'episodes',episode);
  const upload=path.join(folder,'steps/step_000/observation.jpg');
  await evaluate("document.querySelector('.image-card').closest('fieldset').querySelector('details').open=true");
  const doc=await send('DOM.getDocument'),file=await send('DOM.querySelector',{nodeId:doc.root.nodeId,selector:'input[type=file]'});
  await send('DOM.setFileInputFiles',{nodeId:file.nodeId,files:[upload]});
  await wait("document.querySelector('.asset-button[aria-label^=\"加入图片 upload_\"]')");
  await evaluate("document.querySelector('.asset-button[aria-label^=\"加入图片 upload_\"]').click()");
  await wait("document.querySelectorAll('.image-card').length===2");
  await evaluate("document.querySelectorAll('.image-card')[1].querySelector('button').click()");
  await evaluate("(()=>{const field=document.querySelector('.image-card textarea');field.value='Earlier doorway as a reference.';field.dispatchEvent(new Event('input'));document.querySelector('.preview-panel').open=true})()");
  await wait("document.querySelector('#saved').textContent.includes('同步') && document.querySelector('#preview').textContent.includes('Earlier doorway')");
  assert.ok((await evaluate("document.querySelector('#preview').textContent")).includes('Follow the corridor'));
  assert.ok((await evaluate("document.querySelector('#injection-status').textContent")).includes('已替换'));
  await screenshot('simple-composed.png');await send('Page.reload');
  await wait("document.querySelectorAll('#plugins fieldset').length===3 && document.querySelectorAll('.image-card').length===2");
  assert.equal(await evaluate("document.querySelector('textarea[aria-label=\"本轮 instruction\"]').value"),'Follow the corridor and stop beside the doorway.');
  assert.equal(await evaluate("document.querySelector('.image-card textarea').value"),'Earlier doorway as a reference.');
  await evaluate("window.scrollTo(0,450);window.qaInput=document.querySelector('textarea[aria-label=\"完整正文（包含动作历史）\"]')");
  const y=await evaluate('scrollY');await sleep(1300);
  assert.ok(Math.abs(await evaluate('scrollY')-y)<2);assert.equal(await evaluate("window.qaInput===document.querySelector('textarea[aria-label=\"完整正文（包含动作历史）\"]')"),true);
  await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
  await screenshot('simple-mobile.png');assert.ok(await evaluate('document.documentElement.scrollWidth<=innerWidth+1'));
  await send('Emulation.setDeviceMetricsOverride',{width:1440,height:960,deviceScaleFactor:1,mobile:false});
  async function clickSubmit(){
    await evaluate("document.querySelector('#submit').scrollIntoView({block:'center'})");
    const pos=await evaluate("(()=>{const r=document.querySelector('#submit').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()");
    await send('Input.dispatchMouseEvent',{type:'mousePressed',...pos,button:'left',clickCount:1});
    await send('Input.dispatchMouseEvent',{type:'mouseReleased',...pos,button:'left',clickCount:1});
  }
  await clickSubmit();await wait("document.querySelector('#position').textContent.includes('step "+(start+2)+" ') && !document.querySelector('#submit').disabled");
  const call=JSON.parse(fs.readFileSync(path.join(folder,'steps/step_'+String(start).padStart(3,'0')+'/calls/call_0000/call.json')));
  const request=JSON.parse(fs.readFileSync(path.join(folder,'steps/step_'+String(start).padStart(3,'0')+'/calls/call_0000/request.json')));
  assert.deepEqual(request.messages.map(m=>m.role),['user']);assert.deepEqual(call.input_history,['TURN_RIGHT']);
  assert.deepEqual(call.images.map(i=>i.source_kind),['upload','observation']);
  assert.ok(request.messages[0].content[1].text.includes('Earlier doorway'));
  assert.ok(request.messages[0].content[2].image_url.file);
  assert.equal(JSON.parse(fs.readFileSync(path.join(runRoot,'web/qa_payloads.json'))).length,1);
  await sleep(900);assert.equal(JSON.parse(fs.readFileSync(path.join(runRoot,'web/qa_payloads.json'))).length,1,'next round must pause');
  if(manualStop){await evaluate("window.confirm=()=>true;document.querySelector('#stop').click()");}else await clickSubmit();
  await wait("document.querySelector('#phase').textContent==='本批已结束'");
  const result=JSON.parse(fs.readFileSync(path.join(folder,'episode.json')));
  assert.equal(result.execution_status,'completed');assert.equal(result.total_steps,start+3);
  assert.equal(result.termination_source,manualStop?'manual_stop':'model_stop');
  const evidence=JSON.parse(fs.readFileSync(path.join(folder,'interventions/replay.json')));
  assert.equal(evidence.status,'verified');assert.ok(evidence.checks.every(row=>row.verified));
  assert.equal(result.replay.prefix_steps,start);
  await screenshot('simple-completed.png');
  await send('Page.navigate',{url:base+'/report/'});
  await wait("document.querySelector('#position')?.textContent.includes('STEP 0') && document.querySelector('#observation img')?.naturalWidth>0");
  assert.ok((await evaluate("document.querySelector('#step-panel').textContent")).includes('重放'));
  await evaluate("document.querySelector('#seek').value="+start+";document.querySelector('#seek').dispatchEvent(new Event('input'))");
  assert.ok((await evaluate("document.querySelector('#step-panel').textContent")).includes('Follow the corridor'));
  await screenshot('simple-report.png');
  assert.equal(networkErrors.length,0,networkErrors.join('\n'));
  console.log(JSON.stringify({ok:true,start_step:start,manual_stop:manualStop,checks:['three editable fields','no system or separate history editor','no comparison controls','verified prefix without API','inline history','image and caption pairing','draft refresh','stable scroll and DOM','mobile layout','one submit executes batch then pauses','continued run or manual stop','same-port report URL'],total_steps:result.total_steps}));
} finally {chrome.kill('SIGTERM');await sleep(300);fs.rmSync(profile,{recursive:true,force:true});}
