import { node, label } from './common.js';
export const version=1;
export function render(container, context) {
  const {step,episode,selectedCall,selectCall,openImage}=context;
  const origin=episode.calls.find(call=>call.id===step.call_id);
  const group=step.comparison||episode.steps?.find(item=>item.step===origin?.step)?.comparison;
  if(!group?.candidates?.length)return;
  container.append(label('同一步的候选比较 / 锚定 STEP '+group.step));
  const scroll=node('div',null,'table-scroll'),table=node('table',null,'comparison-table'),head=node('tr');
  for(const text of ['候选 / 输入','动作与 reason','试执行结果','选择与执行','查看'])head.append(node('th',text));
  table.append(head);
  const names={instruction:'instruction',prompt:'完整 prompt',history:'动作历史',images:'图片'};
  for(const candidate of group.candidates) {
    const row=node('tr'), chosen=candidate.id===group.selected_call_id;
    const viewed=candidate.id===(selectedCall||origin?.id||group.candidates[0]?.id);
    if(chosen)row.classList.add('comparison-chosen');
    const first=node('td');first.append(node('strong',candidate.label),
      node('p',(candidate.edited_plugins||[]).map(id=>names[id]||id).join('、')||'默认输入','caption'),
      node('small','图 '+candidate.image_count+' · 历史 '+(candidate.input_history?.length||0)),
      node('small','输入 '+(candidate.input_sha256||'').slice(0,12)));
    const model=node('td');model.append(node('p',candidate.actions?.join(' → ')||'无有效动作','mono'),
      node('p',candidate.reason||'未记录 reason','comparison-reason'));
    const trial=node('td');
    if(candidate.trial) {
      const result=candidate.trial;
      trial.append(node('p',(result.restored?'已恢复起点':'恢复核对失败')+' · '+result.status,'caption'),
        node('p','位移 '+Number(result.displacement_m||0).toFixed(2)+' m · 碰撞 '+(result.collision_count??'—'),'caption'));
      if(result.image) {
        const image=node('img');image.src=result.image;image.alt=candidate.label+' 试执行后的观察';
        image.onclick=()=>openImage(result.image,image.alt);trial.append(image);
      }
      if(result.error)trial.append(node('p',result.error,'error'));
    } else trial.append(node('small','仅请求模型，未试执行'));
    const status=node('td');status.append(node('p',chosen?(group.selected_by==='automatic'?'直接采用':'人工选中'):'未选中','caption'));
    const actual=step.call_id===candidate.id;
    status.append(node('p',actual?(step.execution_status==='completed'?'本步实际动作来源':'本步执行未确认'):'本步未使用','caption'),
      node('small',candidate.status));
    const cell=node('td'),button=node('button',viewed?'正在查看':'查看输入与回复');
    button.onclick=()=>selectCall(candidate.id);cell.append(button);
    row.append(first,model,trial,status,cell);table.append(row);
  }
  scroll.append(table);container.append(scroll);
}
