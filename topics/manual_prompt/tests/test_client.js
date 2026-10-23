// Exercise the actual page script with a small DOM stub; no browser packages.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const html = fs.readFileSync(process.argv[2], 'utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const storage = new Map();
const initial = {phase:'starting',branch:'test',output_path:'/tmp/test'};
const waiting = {phase:'waiting',branch:'test',output_path:'/tmp/test',request_id:'request-1',
  original_instruction:'Original',previous_instruction:'Previous',draft_instruction:'Previous',
  draft_note:'',draft_revision:0,step:2,round:2,action_history:['MOVE_FORWARD'],preview:'fixed prompt',
  preview_before:'Fixed\nInstruction: ',preview_after:'\nStep: 2',
  result:null,diagnostic_image:null,previous_reply:null,can_next:false};
async function page(noStorage=false){
  const elements=new Map(),calls=[];
  const element=id=>{if(!elements.has(id))elements.set(id,{value:'',_textContent:'',textWrites:0,disabled:false,src:null,
    get textContent(){return this._textContent;},set textContent(value){this._textContent=value;this.textWrites++;},
    classList:{toggle(){}},addEventListener(name,handler){this[name]=handler;},getAttribute(name){return this[name];}});return elements.get(id);};
  const context=vm.createContext({document:{getElementById:element},console,
    window:{addEventListener(){}},confirm:()=>true,
    localStorage:{getItem:key=>{if(noStorage)throw Error('disabled');return storage.get(key)||null;},
      setItem:(key,value)=>{if(noStorage)throw Error('disabled');storage.set(key,value);},removeItem:key=>storage.delete(key)},
    setTimeout:()=>1,clearTimeout:()=>{},
    fetch:async(path,options)=>{calls.push({path,body:options.body?JSON.parse(options.body):null});return {ok:true,json:async()=>path==='/state'?initial:{ok:true}};}});
  vm.runInContext(script,context);
  await new Promise(resolve=>setImmediate(resolve));
  context.render(waiting);
  return {context,element,calls};
}
(async()=>{
  const first=await page();
  first.element('instruction').value='Multi-line\n当前阶段';
  first.element('note').value='private memo';
  first.element('instruction').input();
  assert.equal(first.element('preview').textContent,'Fixed\nInstruction: Multi-line\n当前阶段\nStep: 2');
  // Polling must preserve selected text: unchanged content must keep its DOM node.
  const originalWrites=first.element('original').textWrites;
  const previewWrites=first.element('preview').textWrites;
  first.context.render(waiting);
  first.context.render(waiting);
  assert.equal(first.element('original').textWrites,originalWrites);
  assert.equal(first.element('preview').textWrites,previewWrites);
  // Browser cache is synchronous: reload before the delayed HTTP autosave.
  const refreshed=await page();
  assert.equal(refreshed.element('instruction').value,'Multi-line\n当前阶段');
  assert.equal(refreshed.element('note').value,'private memo');
  refreshed.element('restore').onclick();
  assert.equal(refreshed.element('instruction').value,'Original');
  refreshed.element('reuse').onclick();
  assert.equal(refreshed.element('instruction').value,'Previous');
  await refreshed.element('submit').onclick();
  await refreshed.element('submit').onclick();
  assert.equal(refreshed.calls.filter(call=>call.path==='/submit').length,1);
  assert.equal(refreshed.element('submit').disabled,true);
  assert.equal(refreshed.element('instruction').readOnly,true);
  assert.equal(refreshed.element('instruction').disabled,false);
  refreshed.context.render({...waiting,phase:'calling'});
  assert.equal(refreshed.element('stop').disabled,false);
  await refreshed.element('stop').onclick();
  assert.equal(refreshed.calls.filter(call=>call.path==='/stop').length,1);
  refreshed.context.render({...waiting,phase:'finished'});
  assert.equal(refreshed.element('stop').disabled,true);
  assert.equal(refreshed.calls.find(call=>call.path==='/submit').body.instruction,'Previous');
  const restricted=await page(true);
  restricted.element('instruction').value='Works without localStorage';
  restricted.element('instruction').input();
  await restricted.element('submit').onclick();
  assert.equal(restricted.calls.filter(call=>call.path==='/submit').length,1);
  console.log('Client checks passed: refresh, multiline drafts, restore/reuse, duplicate submit, unavailable browser storage.');
})().catch(error=>{console.error(error);process.exitCode=1;});
