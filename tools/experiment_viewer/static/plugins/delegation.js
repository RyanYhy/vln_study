import { node, label, images } from './common.js';

export const version = 6;

let legStripScroll = 0;
let legStripEpisode = '';
let restoringLegStrip = false;

const callNumber = id => Number(String(id || '').replace(/\D/g, '')) || 0;

function buildLegs(episode) {
  const calls = [...(episode.calls || [])].sort((a, b) => callNumber(a.id) - callNumber(b.id));
  const planners = calls.filter(call => call.extensions?.role === 'planner');
  let instruction = episode.instruction || '';
  let seenImages = 0;
  let actionFrom = 0;
  return planners.map((planner, index) => {
    const allImages = planner.images || [];
    const fresh = allImages.slice(seenImages);
    const earlier = allImages.slice(0, seenImages);
    const written = planner.extensions?.instruction || '';
    const decision = planner.extensions?.decision || (planner.actions || [])[0] || '';
    const changed = Boolean(written) && written !== instruction;
    const leg = {
      index: planner.extensions?.leg_index || index + 1,
      planner, fresh, earlier, decision, changed,
      before: instruction,
      after: decision === 'stop' ? '' : (written || instruction),
      actionFrom,
      actionTo: Number(planner.extensions?.actions_used ?? planner.step),
    };
    if (decision !== 'stop') instruction = written || instruction;
    seenImages = allImages.length;
    actionFrom = leg.actionTo;
    return leg;
  });
}

function goToStep(episode, stepNumber) {
  const seek = document.querySelector('#seek');
  const index = (episode.steps || []).findIndex(item => item.step === stepNumber);
  if (!seek || index < 0) return;
  seek.value = String(index);
  seek.dispatchEvent(new Event('input'));
}

function decisionText(decision) {
  if (decision === 'stop') return 'STOP · 结束 episode';
  if (decision === 'look_around') return 'LOOK · 四向图';
  if (decision === 'continue') return 'CONTINUE · 再走一段';
  return decision || '未记录决定';
}

function motionText(info) {
  const motion = info.decision === 'look_around' ? 'look_around' : info.next_motion;
  const done = info.executed_motion === info.next_motion || info.executed_motion == null;
  const table = {
    look_around: '先看前、左、后、右，不转向',
    forward: '向前，交给低层',
    turn_left: '向左转 30°',
    turn_right: '向右转 30°',
    '90': done ? '向左转 90°，正对左视图' : '要求向左转 90°，这次不执行',
    '180': done ? '转到正对后视图，180°' : '要求转到正对后视图，这次不执行',
    '-90': done ? '向右转 90°，正对右视图' : '要求向右转 90°，这次不执行',
    turn_around: done ? '转到正对后视图，180°' : '要求转到正对后视图，这次不执行',
  };
  return table[motion] || '';
}

function phaseLabel(leg) {
  const phase = leg.planner.extensions?.phase;
  if (phase === 'look') return '四向图';
  if (phase === 'stop_check') return 'STOP 确认';
  if (phase === 'start' || leg.planner.extensions?.opening) return '开局';
  return '交回';
}

function renderLegBar(container, episode, legs, activeIndexes) {
  const episodeKey = `${episode.scene_id || ''}:${episode.episode_id}`;
  if (legStripEpisode !== episodeKey) {
    legStripEpisode = episodeKey;
    legStripScroll = 0;
  }
  const bar = node('div', null, 'leg-strip');
  legs.forEach(leg => {
    const button = node('button', null, 'leg-chip' + (activeIndexes.has(leg.index) ? ' is-active' : ''));
    button.type = 'button';
    button.append(node('b', `第 ${leg.index} 问`));
    button.append(node('span', `step ${leg.planner.step} ${phaseLabel(leg)}`));
    button.append(node('span', decisionText(leg.decision).split(' · ')[0], 'leg-decision'));
    button.addEventListener('click', () => {
      legStripScroll = bar.scrollLeft;
      goToStep(episode, leg.planner.step);
    });
    bar.append(button);
  });
  bar.addEventListener('scroll', () => { if (!restoringLegStrip) legStripScroll = bar.scrollLeft; });
  container.append(label('PLANNER 提问 · 点一问跳到那一步'), bar);
  const restore = legStripScroll;
  requestAnimationFrame(() => {
    if (!bar.isConnected) return;
    restoringLegStrip = true;
    bar.scrollLeft = restore;
    restoringLegStrip = false;
    legStripScroll = bar.scrollLeft;
  });
}

function renderInstruction(container, leg) {
  const phase = leg.planner.extensions?.phase;
  const info = leg.planner.extensions || {};
  if (info.stage_count) {
    container.append(node('p', `阶段 ${info.stage_index} / ${info.stage_count} · ${info.stage_text || ''}`, 'call-note'));
  }
  if (info.stop_deferred) {
    container.append(node('p', '当前阶段还不是最后一个，这次 STOP 不结束 episode。', 'call-note'));
  }
  container.append(label('这一问之前的句子'));
  const box = node('div', null, 'instruction-change');
  box.append(node('p', leg.before || '未记录上一段指令', 'before'));
  if (leg.decision === 'look_around') {
    box.append(node('p', leg.changed
      ? '这一问写下了新句子，同一步的四向图回复仍可以再改。'
      : '这一问是 look_around，没有写新句子。同一步的下一张卡片才决定低层接下来用哪一句。', 'same'));
    if (leg.changed) box.append(node('p', leg.after, 'after'));
  } else if (leg.decision === 'stop' && info.stop_deferred) {
    box.append(node('p', '当前阶段还没走完，这次 STOP 不结束 episode，低层继续当前阶段。', 'same'));
  } else if (leg.decision === 'stop' && phase !== 'stop_check') {
    box.append(node('p', '前视上的 STOP 还没有被接受。同一步的下一张卡片看完四向图，才决定停下还是继续。', 'same'));
  } else if (leg.decision === 'stop') {
    box.append(node('p', '这一问确认停下，没有再写给低层的句子。', 'after'));
  } else if (leg.changed) {
    box.append(node('p', '这一问改成下面这句，随后的低层 prompt 用它。', 'same'));
    box.append(node('p', leg.after, 'after'));
  } else {
    box.append(node('p', '这一问没有写新句子，低层继续用上面这句。', 'same'));
  }
  if (info.instruction_rejected) {
    box.append(node('p', `这句和后面阶段的原文太像，没有交给低层：${info.rejected_instruction || ''}`, 'same'));
  }
  container.append(box);
}

function renderPlanner(container, episode, leg, openImage) {
  const info = leg.planner.extensions || {};
  const card = node('section', null, 'planner-card');
  const head = node('div', null, 'step-top');
  head.append(node('span', `第 ${leg.index} 问 · step ${leg.planner.step}`, 'mono'));
  head.append(node('span', decisionText(leg.decision), 'badge planner-badge'));
  card.append(head);
  const intro = info.phase === 'start'
    ? '这一步还没有让低层走。Planner 先看前视，可以要求四向图。'
    : info.phase === 'look'
      ? 'Planner 要求看四向图。身体没动。这一问可以选择 90°、180° 或 -90°。'
      : info.phase === 'stop_check'
        ? 'Planner 说过 STOP。原地补了四向图，这一问才能真正停下。'
        : info.opening
          ? '这一步还没有让低层走。Planner 先看同一位置的前、左、后、右四张图。'
          : `低层先执行 step ${leg.actionFrom}–${Math.max(leg.actionFrom, leg.actionTo - 1)}，然后在 step ${leg.planner.step} 把这一段交回来。`;
  card.append(node('p', intro, 'call-note'));
  const followUp = info.phase === 'look' || info.phase === 'stop_check';
  card.append(label(info.phase === 'start' || followUp || info.opening ? '为什么现在看' : '为什么交回'));
  card.append(node('p', (info.handback || []).join('；') || '未记录交回原因', 'reason'));
  if (!followUp) {
    card.append(label('这一段低层实际走过的动作'));
    const actions = node('div', null, 'history');
    for (const action of info.leg_actions || []) actions.append(node('span', action));
    if (!(info.leg_actions || []).length) actions.append(node('small', '这一段没有执行动作'));
    card.append(actions);
    const stats = node('dl', null, 'planner-stats');
    for (const [name, value] of [
      ['已用动作', info.actions_used == null ? '—' : `${info.actions_used} / 50`],
      ['这段轨迹', info.path_length_m == null ? '—' : `${info.path_length_m} m`],
      ['净位移', info.net_displacement_m == null ? '—' : `${info.net_displacement_m} m`],
      ['无效前进', info.invalid_forwards == null ? '—' : String(info.invalid_forwards)],
    ]) {
      stats.append(node('dt', name), node('dd', value));
    }
    card.append(stats);
  }
  if (leg.fresh.length) {
    const four = info.phase === 'look' || info.phase === 'stop_check' || info.opening;
    card.append(label(four
      ? `四向图 · ${leg.fresh.length} 张`
      : `这次新交给 Planner 的前视 · ${leg.fresh.length} 张`));
    card.append(images(leg.fresh, openImage));
  }
  if (leg.earlier.length) {
    const older = node('details');
    older.append(node('summary', `对话里还留着前面 ${leg.earlier.length} 张图`));
    older.append(images(leg.earlier, openImage));
    card.append(older);
  }
  card.append(label('Planner 的选择'));
  const choice = node('p', null, 'reason');
  const side = info.image_side === 'left' ? '画面左侧' : info.image_side === 'right' ? '画面右侧' : info.image_side === 'center' ? '画面正中' : '';
  const action = motionText(info) || side || '未给动作';
  choice.textContent = info.target ? `${info.target} · ${action}` : action;
  card.append(choice);
  const executed = info.executed_motion || (info.executed_motion == null ? info.next_motion : '');
  if (executed === '180' || executed === 'turn_around') {
    card.append(node('p', '程序转到正对刚才的后视图，180°，计入 50 步。转完用新的前视再次交给 Planner，不把这一转交给低层。', 'call-note'));
  } else if (executed === '90') {
    card.append(node('p', '程序转到正对刚才的左视图，90°，计入 50 步。转完用新的前视再次交给 Planner。', 'call-note'));
  } else if (executed === '-90') {
    card.append(node('p', '程序转到正对刚才的右视图，90°，计入 50 步。转完用新的前视再次交给 Planner。', 'call-note'));
  } else if (executed === 'turn_left' || executed === 'turn_right' || info.image_side === 'left' || info.image_side === 'right') {
    card.append(node('p', '程序自己转向 30°，不把这一转交给低层，然后用新画面再次交给 Planner。', 'call-note'));
  }
  card.append(label('Planner 的回应'));
  card.append(node('p', leg.planner.reason || '未记录 reason', 'reason'));
  renderInstruction(card, leg);
  container.append(card);
}

function renderWalker(container, episode, step, legs, openImage) {
  const calls = (step.calls || []).map(id => episode.calls.find(call => call.id === id)).filter(Boolean);
  const walker = calls.find(call => call.id === step.call_id && call.extensions?.role === 'walker')
    || calls.find(call => call.extensions?.role === 'walker');
  if (!walker && step.action_source === 'planner') {
    const planner = calls.find(call => call.extensions?.role === 'planner')
      || legs.find(leg => leg.planner.id === step.call_id)?.planner;
    const motion = planner?.extensions?.executed_motion || planner?.extensions?.next_motion;
    const note = motion === '180' || motion === 'turn_around'
      ? '这一步是 Planner 选定后视图后，由程序转到正对后视图。这一转计入 50 步。'
      : motion === '90'
        ? '这一步是 Planner 选定左视图后，由程序转 90°。这一转计入 50 步。'
        : motion === '-90'
          ? '这一步是 Planner 选定右视图后，由程序转 90°。这一转计入 50 步。'
          : motion === 'turn_left' || motion === 'turn_right'
            ? '这一步是 Planner 选定转向后，由程序执行的 30° 转向。'
            : '这一步是 Planner 选定画面一侧后，由程序执行的转向。';
    container.append(node('p', note, 'call-note'));
    return;
  }
  if (!walker && step.action_source === 'system') {
    container.append(node('p', '这一步是系统 STOP，没有新的低层回复。', 'call-note'));
    return;
  }
  if (!walker) return;
  const upcoming = legs.find(leg => callNumber(leg.planner.id) > callNumber(walker.id));
  const card = node('section', null, 'walker-card');
  card.append(label('随后的低层动作'));
  card.append(node('p', upcoming
    ? `这些动作从这一步开始执行，到 step ${upcoming.planner.step} 再交给 Planner。`
    : '这次之后没有再交给 Planner。', 'call-note'));
  card.append(label('低层 prompt 里的句子'));
  card.append(node('p', walker.extensions?.instruction || '未记录', 'reason'));
  const askedHere = legs.some(leg => leg.planner.step === step.step && callNumber(leg.planner.id) < callNumber(walker.id));
  if (askedHere) {
    card.append(node('p', '低层是在这一 step 的 Planner 回复之后调用的。上面每一问只说明那一问有没有改句子；这里才是放进 prompt 的句子。', 'call-note'));
  }
  card.append(label('低层这次输出'));
  const batch = node('div', null, 'history');
  for (const action of walker.actions || []) batch.append(node('span', action));
  card.append(batch);
  if (walker.reason) card.append(node('p', walker.reason, 'reason'));
  if (walker.images?.length) {
    card.append(label('低层这次看到的前视'));
    card.append(images(walker.images, openImage));
  }
  container.append(card);
}

export function render(container, { step, episode, openImage }) {
  const legs = buildLegs(episode);
  if (!legs.length) {
    container.append(node('p', '这条记录里没有 Planner 调用。', 'call-note'));
    return;
  }
  const onThisStep = legs.filter(leg => leg.planner.step === step.step);
  const reviewed = onThisStep[0]
    || (step.action_source === 'planner' ? legs.find(leg => leg.planner.id === step.call_id) : null);
  const walking = legs.find(leg => step.step >= leg.actionFrom && step.step < leg.planner.step);
  const active = new Set((onThisStep.length ? onThisStep : walking ? [walking] : []).map(leg => leg.index));
  renderLegBar(container, episode, legs, active);
  if (onThisStep.length > 1) {
    container.append(node('p', `step ${step.step} 里 Planner 被连续问了 ${onThisStep.length} 次，身体还没动，步数也还没加。下面按提问顺序排列。`, 'call-note'));
  }
  if (onThisStep.length) {
    for (const leg of onThisStep) renderPlanner(container, episode, leg, openImage);
  } else if (reviewed) renderPlanner(container, episode, reviewed, openImage);
  else if (walking) {
    const previous = legs[legs.indexOf(walking) - 1];
    const motion = previous?.planner.extensions?.executed_motion || previous?.planner.extensions?.next_motion;
    const note = motion === '180' || motion === 'turn_around'
      ? `当前是程序在转到正对后视图。转到 step ${walking.planner.step} 再用新的前视交给 Planner。`
      : motion === '90'
        ? `当前是程序在转到正对左视图。转到 step ${walking.planner.step} 再用新的前视交给 Planner。`
        : motion === '-90'
          ? `当前是程序在转到正对右视图。转到 step ${walking.planner.step} 再用新的前视交给 Planner。`
      : motion === 'turn_left' || motion === 'turn_right' || previous?.planner.extensions?.image_side === 'left' || previous?.planner.extensions?.image_side === 'right'
        ? `当前是程序在转 30°。转到 step ${walking.planner.step} 再用新的前视交给 Planner。`
      : walking.actionFrom === 0
        ? `当前是低层在走，从开局走到 step ${walking.planner.step} 才交给 Planner。`
        : `当前是低层在走。Planner 上一次在 step ${walking.actionFrom} 让它继续，下一次交回是 step ${walking.planner.step}。`;
    container.append(node('p', note, 'call-note'));
  }
  renderWalker(container, episode, step, legs, openImage);
}
