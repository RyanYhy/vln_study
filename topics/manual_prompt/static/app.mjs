import { el } from './plugins/base.mjs';
const token=document.querySelector('meta[name=manual-token]').content, $=id=>document.getElementById(id);
const headers={'Content-Type':'application/json','X-Manual-Token':token};
const phases={starting:'准备中',preparing:'加载 episode',waiting:'等待人工确认',calling:'模型请求中',executing:'执行动作',stopping:'执行人工 STOP',episode_finished:'Episode 已结束',finished:'本批已结束',interrupted:'实验中断',aborting:'正在退出'};
let state,requestId,context,revision=0,changedVersion=0,instances=[],saving,submitting=false;
const modules=new Map();
async function api(path,body){
  const response=await fetch(path,{method:body===undefined?'GET':'POST',headers,body:body===undefined?undefined:JSON.stringify(body)});
  const data=await response.json();if(!response.ok)throw Error(data.error||'请求失败');return data;
}
const setText=(id,value)=>{const text=value??'';if($(id).textContent!==text)$(id).textContent=text;};
const setImage=(id,value)=>{$(id).hidden=!value;if(value&&$(id).getAttribute('src')!==value)$(id).src=value;};
const assetUrl=id=>'/asset/'+encodeURIComponent(id)+'?token='+encodeURIComponent(token);
const cacheKey=()=>'manual-context:'+token+':'+requestId;
function cacheDraft(){try{localStorage.setItem(cacheKey(),JSON.stringify({editor:context.draft,revision}));}catch{}}
function error(message){setText('message',message);}
function changed(){
  changedVersion++;revision++;cacheDraft();setText('saved','草稿保存中…');clearTimeout(saving);saving=setTimeout(save,350);
}
function renderPreview(messages){
  const root=$('preview');root.replaceChildren();
  const used=context?.draft.prompt.template.includes('{{instruction}}');
  setText('injection-status',used?'本轮 instruction 已替换到下方正文中。':'正文未引用 {{instruction}}，上方 instruction 不会额外发送。');
  for(const message of messages){
    const section=el('section',null,'preview-message');section.append(el('div',message.role.toUpperCase(),'section-label'));
    const content=typeof message.content==='string'?[{type:'text',text:message.content}]:message.content;
    for(const block of content){
      if(block.type==='text')section.append(el('p',block.text,'preview-text'));
      if(block.type==='image_url'){const image=el('img');image.className='preview-image';image.src=assetUrl(block.image_url.asset_id);image.alt=block.image_url.asset_id;section.append(image);}
    }
    root.append(section);
  }
}
async function save(){
  if(!context||state.phase!=='waiting'||submitting)return;
  const id=requestId,version=changedVersion;
  try{
    const result=await api('/draft',{request_id:id,editor:context.draft,note:"",revision:++revision});
    if(id===requestId&&version===changedVersion&&!submitting){renderPreview(result.preview_messages);setText('saved','草稿与预览已同步');error('');}
  }catch(failure){if(id===requestId&&!submitting&&state.phase==='waiting'){error(failure.message);setText('saved','草稿保留在浏览器');}}
}
async function mountEditors(s){
  context={draft:structuredClone(s.editor),state:s,assetUrl,changed,error,upload:async(data_url,name)=>{
    const result=await api('/upload',{request_id:requestId,data_url,name});
    const fresh=await api('/state');context.state=fresh;state=fresh;instances.forEach(instance=>instance.refresh());return result.asset;
  }};
  let cached;try{cached=JSON.parse(localStorage.getItem(cacheKey()));}catch{}
  if(cached){context.draft=cached.editor;revision=Math.max(revision,cached.revision||0);}
  instances=[];$('plugins').replaceChildren();
  for(const manifest of s.plugins){
    if(!modules.has(manifest.module))modules.set(manifest.module,import(manifest.module));
    const {default:Plugin}=await modules.get(manifest.module);
    const section=el('section',null,'editor-panel');section.append(el('div',manifest.id.toUpperCase(),'section-label'),el('h3',manifest.title));
    const fieldset=el('fieldset');section.append(fieldset);$('plugins').append(section);
    const instance=new Plugin();instance.mount(fieldset,context);instances.push(instance);
  }
  renderPreview(s.preview_messages);changedVersion=0;
  if(cached){changed();await save();}
}
function controls(){
  const editable=state?.phase==='waiting'&&!submitting;
  for(const fieldset of $('plugins').querySelectorAll('fieldset'))fieldset.disabled=!editable;
  $('submit').disabled=!editable;$('refresh-preview').disabled=!editable;
  $('stop').disabled=!['waiting','calling','executing'].includes(state?.phase);
}
async function render(s){
  state=s;
  if(s.editor_version!==3){setText('phase','请重启实验进程');error('当前进程仍使用旧版编辑器。退出旧进程后，用新 tag 启动精简版。');$('submit').disabled=true;return;}
  setText('phase',phases[s.phase]||s.phase);
  $('replay-status').hidden=!s.replay;if(s.replay)setText('replay-status','从 '+s.replay.source_run+' 的 step '+s.replay.start_step+' 复跑 · '+(s.replay.status==='verified'?'原画面与状态已核对':'正在重放动作前缀'));
  setText('status','分支 '+(s.branch||'manual')+' · Episode '+(s.episode_id??'—')+' · Repeat '+(s.repeat??1));
  setText('position','step '+(s.step??0)+' / 100 · call round '+(s.round??0));
  setText('path',s.output_path);setText('original',s.original_instruction);
  setText('actual-history','实际最近动作：'+((s.action_history||[]).join(' → ')||'无'));setImage('image',s.image);
  setText('actions',s.previous_reply?.actions.join(' → ')||'尚未调用模型');setText('reason',s.previous_reply?.reason||'');
  if(s.phase==='waiting'&&s.request_id!==requestId){
    requestId=s.request_id;revision=s.draft_revision||0;submitting=false;error('');
    try{await mountEditors(s);}catch(failure){requestId=null;throw failure;}
    setText('saved','草稿已加载');
  }else if(context){context.state=s;instances.forEach(instance=>instance.refresh());}
  const ended=['episode_finished','finished'].includes(s.phase);$('result-panel').hidden=!ended||!s.result;
  if(ended&&s.result){
    const r=s.result;setText('metrics','SR '+r.success+' · SPL '+Number(r.spl).toFixed(3)+' · Oracle '+r.oracle_success+'\nNE '+Number(r.distance_to_goal).toFixed(2)+' m · '+r.total_steps+' steps · '+r.termination_source);setImage('diagnostic',s.diagnostic_image);
  }
  $('next').hidden=!s.can_next;$('summary-panel').hidden=!s.summary;if(s.summary)setText('summary',JSON.stringify(s.summary,null,2));if(s.error)error(s.error);controls();
}
$('refresh-preview').onclick=save;
async function submit(){
  if(submitting||state.phase!=='waiting')return;
  submitting=true;clearTimeout(saving);cacheDraft();controls();const id=requestId;
  try{
    const result=await api('/submit',{request_id:id,editor:context.draft,note:""});
    try{localStorage.removeItem('manual-context:'+token+':'+id);}catch{}
    if(id===requestId){renderPreview(result.preview_messages);error('已提交，执行本次回复后再次暂停。');}
  }catch(failure){if(id===requestId){submitting=false;error(failure.message);controls();}}
}
$('submit').onclick=submit;
$('stop').onclick=async()=>{
  if(!confirm('执行 STOP 并结束当前 episode？结果会记录为人工停止。'))return;
  try{await api('/stop',{request_id:state.request_id,note:""});error('已请求人工 STOP。');}catch(failure){error(failure.message);}
};
$('abort').onclick=async()=>{
  if(!confirm('暂停并退出？未完成 episode 下次从起点重跑。'))return;
  try{await api('/abort',{});error('正在退出。');}catch(failure){error(failure.message);}
};
$('next').onclick=async()=>{try{await api('/next',{request_id:state.request_id});}catch(failure){error(failure.message);}};
window.addEventListener('pagehide',()=>{
  if(context&&state.phase==='waiting'){cacheDraft();fetch('/draft',{method:'POST',headers,keepalive:true,
    body:JSON.stringify({request_id:requestId,editor:context.draft,note:"",revision:++revision})});}
});
async function poll(){
  try{await render(await api('/state'));}catch(failure){error(failure.message);setText('phase','连接或插件加载失败');}setTimeout(poll,600);
}
poll();
