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
  const target = await send('Target.createTarget', { url: 'about:blank' }, null);
  session = (await send('Target.attachToTarget', { targetId: target.targetId, flatten: true }, null)).sessionId;
  await send('Page.enable'); await send('Runtime.enable'); await send('Network.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 800, deviceScaleFactor: 1, mobile: false });
  await send('Page.navigate', { url: base });
  await wait("document.querySelectorAll('#runs tr').length > 0");
  assert.ok((await evaluate("document.querySelector('#runs .run-description')?.textContent || ''")).length > 0, 'run description must be visible');
  const reportUrl = await evaluate("document.querySelector('#runs a').href");
  await screenshot('library.png');
  await send('Page.navigate', { url: reportUrl + '?episode=10&step=49' });
  await wait("document.querySelector('#position')?.textContent.includes('STEP 49') && document.querySelector('#observation img')?.naturalWidth > 0");
  assert.equal(await evaluate("document.querySelector('#episode-title').textContent.includes('Episode 10')"), true);
  assert.equal(await evaluate("document.querySelectorAll('#episode option').length"), 50);
  await screenshot('report.png');
  await evaluate("document.querySelector('#next').click()");
  await wait("document.querySelector('#position').textContent.includes('STEP 50')");
  assert.equal(await evaluate("document.querySelector('#step-panel').textContent.includes('系统动作')"), true);
  await evaluate("document.querySelector('#seek').value=0;document.querySelector('#seek').dispatchEvent(new Event('input'))");
  await evaluate("document.querySelector('.player-controls').scrollIntoView({block:'start'})");
  const beforePlayback = await evaluate("(()=>{const r=document.querySelector('#play').getBoundingClientRect();return {y:scrollY,top:r.top,x:r.left+r.width/2,clickY:r.top+r.height/2}})()");
  await evaluate("document.querySelector('#play').click()"); await sleep(1250);
  const afterPlayback = await evaluate("({y:scrollY,top:document.querySelector('#play').getBoundingClientRect().top})");
  assert.ok(Math.abs(afterPlayback.y - beforePlayback.y) < 2, `autoplay moved page: ${beforePlayback.y} -> ${afterPlayback.y}`);
  assert.ok(Math.abs(afterPlayback.top - beforePlayback.top) < 2, 'pause button moved while playing');
  await evaluate("window.scrollBy(0,140)");
  const readingY = await evaluate("scrollY");
  await sleep(1050);
  assert.ok(Math.abs((await evaluate('scrollY')) - readingY) < 2, 'autoplay interrupted manual reading position');
  await send('Input.dispatchMouseEvent', { type: 'mousePressed', x: beforePlayback.x, y: beforePlayback.clickY, button: 'left', clickCount: 1 });
  await send('Input.dispatchMouseEvent', { type: 'mouseReleased', x: beforePlayback.x, y: beforePlayback.clickY, button: 'left', clickCount: 1 });
  assert.ok((await evaluate("document.querySelector('#play').textContent")).includes('播放'), 'pause was not clickable at its original position');
  const paused = await evaluate("document.querySelector('#position').textContent");
  await sleep(1200); assert.equal(await evaluate("document.querySelector('#position').textContent"), paused);
  await evaluate("document.querySelector('#seek').value=48;document.querySelector('#seek').dispatchEvent(new Event('input'));document.querySelector('#speed').value='250';document.querySelector('#speed').dispatchEvent(new Event('change'))");
  const endY = await evaluate('scrollY');
  await evaluate("document.querySelector('#play').click()"); await sleep(650);
  assert.ok(Math.abs((await evaluate('scrollY')) - endY) < 2, 'short final step changed document position');
  assert.ok((await evaluate("document.querySelector('#filmstrip').scrollLeft")) > 0, 'thumbnail strip did not reveal the selected step horizontally');
  await evaluate("document.querySelector('#observation button').click()");
  assert.equal(await evaluate("document.querySelector('#image-dialog').open"), true);
  await evaluate("document.querySelector('#close-dialog').click()");
  await evaluate("document.querySelector('#outcome').value='success';document.querySelector('#outcome').dispatchEvent(new Event('change'))");
  await wait("document.querySelector('#episode-result').textContent==='成功' && !document.querySelector('#episode-view').hidden");
  assert.equal(await evaluate("document.querySelectorAll('#episode option').length"), 6);
  await evaluate("document.querySelector('#search').value='no-such-episode';document.querySelector('#search').dispatchEvent(new Event('input'))");
  assert.equal(await evaluate("document.querySelector('#empty').hidden"), false);
  await evaluate("document.querySelector('#search').value='';document.querySelector('#search').dispatchEvent(new Event('input'))");
  await wait("!document.querySelector('#episode-view').hidden");
  const pluginTest = await evaluate(`(async()=>{const plugin=await import('./plugins/multi-image.js');const container=document.createElement('div');const image=document.querySelector('#observation img').getAttribute('src');let selected='';const calls=[{id:'a',conversation_id:'conversation_0',step:0,actions:['MOVE_FORWARD'],reason:'one',images:[{src:image,label:'now'},{src:image,label:'history 1'},{src:image,label:'history 2'}]},{id:'b',conversation_id:'conversation_0',step:0,actions:['TURN_LEFT'],reason:'two',images:[]}];plugin.render(container,{step:{step:0,action:'MOVE_FORWARD',action_source:'model',call_id:'a',action_index_in_call:0,calls:['a','b'],executed_history:[]},episode:{calls},selectCall:id=>selected=id,openImage:()=>{}});container.querySelector('select').value='b';container.querySelector('select').dispatchEvent(new Event('change'));return {images:container.querySelectorAll('img').length,calls:container.querySelectorAll('option').length,selected};})()`);
  assert.deepEqual(pluginTest, { images: 3, calls: 2, selected: 'b' });
  await send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await screenshot('mobile.png');
  assert.equal(await evaluate("document.documentElement.scrollWidth <= window.innerWidth"), true);
  assert.deepEqual(networkErrors, []);
  console.log('Browser passed: run description, fixed reading position, native mouse pause, horizontal thumbnail scrolling, library, deep link, RGB, system STOP, seek, enlargement, filters, plugins, mobile layout.');
} finally {
  for (const item of pending.values()) clearTimeout(item.timeout);
  if (chrome.exitCode === null) {
    chrome.kill('SIGTERM');
    await new Promise(resolve => chrome.once('exit', resolve));
  }
  fs.rmSync(profile, { recursive: true, force: true });
}
