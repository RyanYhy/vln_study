import { createPlayer } from './player.mjs';
import { node } from './plugins/common.js';
const $ = id => document.getElementById(id);
const percent = n => Number.isFinite(n) ? `${(n * 100).toFixed(1)}%` : '—';
const decimal = n => Number.isFinite(n) ? n.toFixed(2) : '—';
const outcome = e => e.execution_status !== 'completed' ? 'incomplete' : e.success ? 'success' : 'failure';
const outcomeText = e => ({ incomplete: '未完成 / 错误', success: '成功', failure: '失败' })[outcome(e)];
let report, episode, plugin, selectedCall = null, generation = 0, filtered = [], lastRenderedStep = null;
let renderedStep = null, renderedCall = null;
const player = createPlayer(renderStep);
function notice(id, items) { $(id).hidden = !items.length; $(id).textContent = items.join('\n'); }
function openImage(src, caption) { $('large-image').src = src; $('large-caption').textContent = caption; $('image-dialog').showModal(); }
$('close-dialog').onclick = () => $('image-dialog').close();
$('image-dialog').onclick = event => { if (event.target === $('image-dialog')) $('image-dialog').close(); };
async function json(path) { const response = await fetch(path); if (!response.ok) throw new Error(`无法读取 ${path}: ${response.status}`); return response.json(); }
function metric(name, value, unit = '') {
  const element = node('div', null, 'metric'); element.append(node('div', name, 'metric-label'));
  const score = node('div', value, 'metric-value'); if (unit) score.append(node('small', unit)); element.append(score); return element;
}
function updateUrl(step) {
  if (!episode) return;
  const url = new URL(location.href);
  url.searchParams.set('episode', episode.episode_id); url.searchParams.set('scene', episode.scene_id);
  url.searchParams.set('repeat', episode.repeat || 1); url.searchParams.set('step', step?.step ?? 0);
  history.replaceState(null, '', url);
}
function revealThumbnail(index) {
  const strip = $('filmstrip'), item = strip.children[index];
  if (!item) return;
  const visible = strip.getBoundingClientRect(), selected = item.getBoundingClientRect();
  // Scroll only this horizontal strip; scrollIntoView also moves the document.
  if (selected.left < visible.left) strip.scrollLeft -= visible.left - selected.left;
  else if (selected.right > visible.right) strip.scrollLeft += selected.right - visible.right;
}
function showObservation(source, caption) {
  const container = $('observation');
  if (!source) { container.replaceChildren(node('p', '本步图像未记录', 'caption')); return; }
  let image = container.querySelector('img');
  if (!image) {
    image = node('img');
    const button = node('button', null, 'image-button'); button.setAttribute('aria-label', '放大当前观察图片');
    button.append(image); button.onclick = () => openImage(image.src, image.alt);
    container.replaceChildren(button);
  }
  image.alt = caption;
  image.onerror = () => { if (image.getAttribute('src') === source) container.replaceChildren(node('p', '图片缺失或无法读取', 'caption')); };
  if (image.getAttribute('src') !== source) image.src = source;
}
function renderStep(state) {
  $('play').textContent = state.playing ? 'Ⅱ 暂停' : '▶ 播放';
  $('seek').value = state.index; $('seek').max = Math.max(0, state.count - 1);
  $('previous').disabled = !state.count || state.index === 0;
  $('next').disabled = !state.count || state.index === state.count - 1;
  $('play').disabled = !state.count;
  if (!episode) return;
  const step = episode.steps[state.index];
  if (step?.step !== lastRenderedStep) selectedCall = null;
  lastRenderedStep = step?.step;
  $('position').textContent = step ? `STEP ${step.step} · ${state.index + 1} / ${state.count}` : '没有已保存 step';
  // Play/pause changes controls only; do not recreate content or reset its scroll state.
  if (step && step === renderedStep && selectedCall === renderedCall) return;
  const workspace = $('step-panel').closest('.workspace');
  // A shorter reason on the next step must not shrink the document under the reader.
  workspace.style.minHeight = `${Math.ceil(workspace.getBoundingClientRect().height)}px`;
  renderedStep = step; renderedCall = selectedCall;
  $('step-panel').replaceChildren();
  if (!step) { $('observation').append(node('p', '该记录没有保存观察图片', 'caption')); return; }
  showObservation(step.observation, `Step ${step.step} 执行前的观察`);
  const provenance = { legacy_saved_input_jpeg: '历史记录中的输入图片副本', legacy_frame_rgb_crop: '从历史 frame.jpg 提取的 RGB 区域', runtime_before_action: '运行时保存的动作执行前观察', missing: '图像未记录' };
  $('observation-note').textContent = `动作执行前的观察 · ${provenance[step.observation_provenance] || step.observation_provenance}`;
  $('map-panel').hidden = !step.map;
  if (step.map) {
    let image = $('map').querySelector('img');
    if (!image) { image = node('img'); image.alt = '评测地图'; $('map').append(image); }
    if (image.getAttribute('src') !== step.map) image.src = step.map;
  }
  $('step-metrics').replaceChildren();
  if (step.before || step.after) {
    const table = node('table'), head = node('tr');
    for (const text of ['指标', '执行前', '执行后']) head.append(node('th', text));
    table.append(head);
    const vector = v => Array.isArray(v) ? v.map(n => Number(n).toFixed(3)).join(', ') : '—';
    const before = step.before || {}, after = step.after || {};
    for (const [name, first, last] of [
      ['位置 x, y, z (m)', vector(before.position), vector(after.position)],
      ['朝向 quaternion (w,x,y,z)', vector(before.rotation_wxyz), vector(after.rotation_wxyz)],
      ['NE (m)', decimal(before.metrics?.distance_to_goal), decimal(after.metrics?.distance_to_goal)],
      ['碰撞', before.metrics?.collisions?.is_collision == null ? '—' : before.metrics.collisions.is_collision ? '是' : '否', after.metrics?.collisions?.is_collision == null ? '—' : after.metrics.collisions.is_collision ? '是' : '否'],
    ]) { const row = node('tr'); for (const text of [name, first, last]) row.append(node('td', text)); table.append(row); }
    $('step-metrics').append(table, node('p', `执行状态：${step.execution_status}`, 'caption'));
  } else $('step-metrics').textContent = '历史跑次未保存逐步位姿与指标，不在此处补造。';
  plugin.render($('step-panel'), { step, episode, selectedCall, openImage,
    selectCall(id) { player.pause(false); selectedCall = id; renderStep(player.state()); } });
  for (const button of $('filmstrip').children) button.setAttribute('aria-current', String(Number(button.dataset.index) === state.index));
  revealThumbnail(state.index);
  updateUrl(step);
}
async function loadEpisode(index, initialStep) {
  const request = ++generation;
  player.pause(false); episode = null; selectedCall = null; lastRenderedStep = null;
  renderedStep = null; renderedCall = null;
  $('step-panel').closest('.workspace').style.minHeight = '';
  $('observation').replaceChildren(); $('map').replaceChildren(); $('step-panel').replaceChildren();
  $('episode-view').hidden = true;
  try {
    const entry = report.episodes.find(e => e.display_id === Number(index));
    const data = await json(entry.file);
    if (request !== generation) return;
    episode = data; $('episode-view').hidden = false;
    $('episode-title').textContent = `Episode ${data.episode_id} · ${data.scene_id} · repeat ${data.repeat || 1}`;
    $('episode-result').textContent = outcomeText(data); $('episode-result').className = `badge ${outcome(data)}`;
    $('instruction').textContent = data.instruction || '未记录 instruction';
    $('episode-metrics').replaceChildren();
    for (const [name, value] of [['SPL', percent(data.spl)], ['NE', `${decimal(data.distance_to_goal)} m`], ['Oracle Success', data.oracle_success == null ? '—' : data.oracle_success ? '是' : '否'], ['执行步数', data.total_steps ?? '—'], ['终止原因', data.termination_reason || '未记录']]) {
      const element = node('span', name); element.append(node('b', value)); $('episode-metrics').append(element);
    }
    notice('episode-warnings', data.warnings || []);
    $('filmstrip').replaceChildren();
    data.steps.forEach((step, i) => {
      const plannerHere = (step.calls || []).some(id => data.calls.find(call => call.id === id)?.extensions?.role === 'planner');
      const button = node('button'); button.dataset.index = i;
      button.setAttribute('aria-label', plannerHere ? `前往 step ${step.step}，这里调用了 Planner` : `前往 step ${step.step}`);
      if (plannerHere) button.classList.add('planner-mark');
      if (step.observation) { const image = node('img'); image.src = step.observation; image.alt = ''; image.loading = 'lazy'; button.append(image); }
      const shortAction = step.action?.replace('MOVE_FORWARD', 'F').replace('TURN_LEFT', 'L').replace('TURN_RIGHT', 'R').replace('STOP', 'STOP') || '待执行';
      button.append(node('span', `${plannerHere ? 'P · ' : ''}S${step.step} ${shortAction}`));
      button.onclick = () => { selectedCall = null; player.select(i); }; $('filmstrip').append(button);
    });
    player.reset(data.steps.length);
    if (initialStep != null) { const i = data.steps.findIndex(s => s.step === Number(initialStep)); if (i >= 0) player.select(i); }
  } catch (error) { if (request === generation) notice('run-warnings', [error.message]); }
}
function filterEpisodes(initial = false) {
  const query = $('search').value.trim().toLowerCase(), selected = $('outcome').value;
  filtered = report.episodes.filter(e => (selected === 'all' || outcome(e) === selected) && `${e.episode_id} ${e.scene_id} ${e.instruction || ''}`.toLowerCase().includes(query));
  filtered.sort((a, b) => (Number(a.episode_id) || 0) - (Number(b.episode_id) || 0) || String(a.scene_id).localeCompare(String(b.scene_id)) || (a.repeat || 1) - (b.repeat || 1));
  $('episode').replaceChildren();
  for (const entry of filtered) { const option = node('option', `Ep ${entry.episode_id} · ${entry.scene_id} · r${entry.repeat || 1} · ${outcomeText(entry)}`); option.value = entry.display_id; $('episode').append(option); }
  $('empty').hidden = Boolean(filtered.length); $('episode-view').hidden = !filtered.length;
  if (!filtered.length) { generation++; episode = null; player.reset(0); return; }
  const params = new URL(location.href).searchParams;
  const wanted = filtered.find(e => String(e.episode_id) === params.get('episode') && (!params.get('scene') || e.scene_id === params.get('scene')) && (!params.get('repeat') || String(e.repeat || 1) === params.get('repeat')));
  const selectedEntry = wanted || filtered[0]; $('episode').value = selectedEntry.display_id;
  loadEpisode(selectedEntry.display_id, initial ? params.get('step') : null);
}
$('previous').onclick = () => { selectedCall = null; player.select(player.state().index - 1); };
$('next').onclick = () => { selectedCall = null; player.select(player.state().index + 1); };
$('play').onclick = () => player.toggle();
$('speed').onchange = e => player.speed(e.target.value);
$('seek').oninput = e => { selectedCall = null; player.select(e.target.value); };
$('episode').onchange = e => loadEpisode(e.target.value);
$('outcome').onchange = () => filterEpisodes(); $('search').oninput = () => filterEpisodes();
document.addEventListener('visibilitychange', () => { if (document.hidden) player.pause(); });
document.addEventListener('keydown', e => {
  if (['INPUT', 'SELECT', 'TEXTAREA'].includes(e.target.tagName) || $('image-dialog').open) return;
  if (e.key === 'ArrowLeft') { e.preventDefault(); $('previous').click(); }
  if (e.key === 'ArrowRight') { e.preventDefault(); $('next').click(); }
  if (e.code === 'Space') { e.preventDefault(); player.toggle(); }
});
try {
  report = await json('report.json');
  if (!/^[a-zA-Z0-9_.-]+$/.test(report.plugin)) throw new Error('无效插件名称');
  plugin = await import(`./plugins/${report.plugin}.js`);
  $('title').textContent = report.topic;
  $('run-meta').textContent = `${report.run_id} · ${report.model || '未记录模型'} · ${report.split || '未记录 split'}`;
  $('run-description').textContent = report.description || '';
  $('run-description').hidden = !report.description;
  $('snapshot').textContent = `跑次时间 ${report.timestamp || '未记录'} · 报告快照 ${report.revision} · 生成于 ${report.generated_at}`;
  const s = report.summary;
  $('metrics').append(metric('完成 / 计划 EPISODES', `${s.episodes_completed ?? '—'} / ${s.episodes_expected ?? report.episodes.length}`), metric('SUCCESS RATE', percent(s.success_rate)), metric('SPL', percent(s.avg_spl)), metric('NAVIGATION ERROR', decimal(s.avg_distance_to_goal), 'm'), metric('ORACLE SUCCESS', percent(s.avg_oracle_success)));
  $('format-note').textContent = `数据格式 ${report.source_format} · 插件 ${report.plugin} v${plugin.version}`;
  notice('run-warnings', report.warnings || []);
  filterEpisodes(true);
} catch (error) { $('title').textContent = '报告读取失败'; notice('run-warnings', [error.message]); }
