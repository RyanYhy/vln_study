import { node, label, history, images } from './common.js';
export const version = 1;
export function render(container, { step, episode, selectedCall, selectCall, openImage }) {
  const top = node('div', null, 'step-top');
  top.append(node('span', `STEP ${step.step}`, 'mono'));
  const source = { model: '模型动作', replay: '重放源跑次动作', manual: '人工动作', system: '系统动作', api_error_fallback: '调用错误后停止', unrecorded_call: '调用未记录' };
  top.append(node('span', source[step.action_source] || step.execution_status || '待执行', 'badge'));
  container.append(top, node('div', step.action || '尚未执行 action', 'action'));
  const calls = (step.calls || []).map(id => episode.calls.find(c => c.id === id)).filter(Boolean);
  const origin = episode.calls.find(c => c.id === step.call_id);
  if (origin && !calls.some(c => c.id === origin.id)) calls.push(origin);
  let call = calls.find(c => c.id === selectedCall) || origin || calls[0];
  if (calls.length > 1) {
    const select = node('select'); select.setAttribute('aria-label', '本步调用');
    for (const candidate of calls) { const option = node('option', candidate.id); option.value = candidate.id; select.append(option); }
    select.value = call.id; select.addEventListener('change', () => selectCall(select.value)); container.append(select);
  }
  let note = step.action_source === 'replay' ? '重放源跑次此前已执行的动作，本步没有重新调用模型。' : step.action_source === 'system' ? '系统达到动作预算后 STOP，没有新的模型回复。' : '未记录关联调用。';
  if (call) {
    note = `${call.conversation_id} · ${call.id} · ${call.status || '未记录状态'}`;
    if (call.id === step.call_id) {
      note += `\n${call.step === step.step ? '本步发起调用' : `沿用 step ${call.step} 的决策`}`;
      note += step.action_index_in_call == null ? '；本步是系统回退动作。' : `；执行动作 ${step.action_index_in_call + 1}/${call.actions?.length || '?'}。`;
    }
    else note += '\n查看本步的其他调用；当前执行动作的来源保持不变。';
  }
  container.append(node('p', note, 'call-note'));
  container.append(label('MODEL REASON / 已输出的原因'), node('p', call?.reason || (step.action_source === 'system' ? '达到 '+(episode.navigation_step_limit ?? 50)+' 步动作预算。' : step.action_source === 'manual' ? '人工强制 STOP。' : step.action_source === 'replay' ? '按源记录重放动作，保持相同的路径前缀。' : '未记录 reason'), 'reason'));
  if (call?.actions?.length) container.append(label('该次调用输出的动作批次'), history(call.actions));
  container.append(label('本次决策实际输入的历史'), history(call?.input_history));
  container.append(label('执行到本步之前的动作历史'), history(step.executed_history || []));
  if (call?.images?.length) container.append(label('该次调用实际输入的图像 / 按发送顺序'), images(call.images, openImage));
  if (call?.extensions && Object.keys(call.extensions).length) {
    container.append(label('实验扩展信息'), node('div', JSON.stringify(call.extensions, null, 2), 'extensions'));
  }
}
