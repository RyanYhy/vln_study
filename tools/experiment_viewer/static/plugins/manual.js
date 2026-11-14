import { render as baseline } from './baseline.js';
import { node, label } from './common.js';
import { render as comparison } from './comparison.js';
export const version=3;
export function render(container,context){
  if(context.episode.replay)container.append(node('p','指定 step 复跑：源跑次 '+context.episode.replay.source_run+'；step '+context.episode.replay.start_step+' 之前为重放动作，此后为本次新决策。','notice'));
  comparison(container,context);
  const origin=context.episode.calls.find(call=>call.id===context.step.call_id);
  const selected=context.episode.calls.find(call=>call.id===context.selectedCall)||origin||context.episode.calls.find(call=>context.step.calls?.includes(call.id));
  if(context.step.action_source==='manual')container.append(node('p','人工强制 STOP；本步没有使用模型输出动作。','notice'));
  if(selected?.extensions){
    const extra=selected.extensions;
    container.append(label('本轮 instruction 字段'),node('p',extra.instruction||'空','reason'));
    if(!extra.instruction_used)container.append(node('p','本轮 prompt 没有引用 instruction 占位符。','notice'));
    if(extra.note)container.append(label('人工备注 / 未传给模型'),node('p',extra.note,'reason'));
    const names={instruction:'instruction',prompt:'完整 prompt',history:'动作历史',images:'图片与说明'};
    if(extra.changed_plugins?.length)container.append(label('输入较上轮变化'),node('p',extra.changed_plugins.map(id=>names[id]||id).join('、'),'reason'));
  }
  baseline(container,{...context,episode:{...context.episode,calls:context.episode.calls.map(call=>({...call,extensions:{}}))}});
}
