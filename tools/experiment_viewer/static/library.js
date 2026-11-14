const $ = id => document.getElementById(id);
const el = (tag, text) => { const node = document.createElement(tag); if (text != null) node.textContent = text; return node; };
const pct = value => Number.isFinite(value) ? `${(value * 100).toFixed(1)}%` : '—';
let reports = [];
const outcome = e => e.execution_status !== 'completed' ? 'incomplete' : e.success ? 'success' : 'failure';
function render() {
  const query = $('query').value.trim().toLowerCase();
  const matchesEpisode = e => (!query || `${e.episode_id} ${e.scene_id}`.toLowerCase().includes(query)) && ($('outcome').value === 'all' || outcome(e) === $('outcome').value);
  let items = [...reports].sort((a, b) => (b.timestamp || '').localeCompare(a.timestamp || '') || b.generated_at.localeCompare(a.generated_at));
  if ($('versions').value === 'latest') {
    const seen = new Set(); items = items.filter(r => { const id = `${r.topic}/${r.run_id}`; if (seen.has(id)) return false; seen.add(id); return true; });
  }
  items = items.filter(r => ['topic', 'model', 'split'].every(k => !$(k).value || r[k] === $(k).value) && (!$('from').value || (r.timestamp || '').slice(0, 10) >= $('from').value) && (!$('to').value || (r.timestamp || '').slice(0, 10) <= $('to').value) && ((!query && $('outcome').value === 'all') || r.episodes.some(matchesEpisode)));
  $('runs').replaceChildren(); $('library-empty').hidden = items.length > 0;
  for (const report of items) {
    const row = el('tr'), first = el('td');
    const description = el('p', report.description || '未填写本轮改动说明'); description.className = 'run-description';
    first.append(el('strong', report.topic), el('small', report.run_id), description, el('small', `跑次 ${report.timestamp || '时间未记录'}`), el('small', `报告快照 ${report.revision}`)); row.append(first);
    const model = el('td'); model.append(el('div', report.model || '—'), el('small', report.split || '—')); row.append(model);
    const s = report.summary;
    row.append(el('td', `${s.episodes_completed ?? '—'} / ${s.episodes_expected ?? report.episodes.length}`));
    for (const key of ['success_rate', 'avg_spl', 'avg_distance_to_goal', 'avg_oracle_success']) {
      const cell = el('td'), value = el('span', key === 'avg_distance_to_goal' ? Number.isFinite(s[key]) ? `${s[key].toFixed(2)} m` : '—' : pct(s[key]));
      if (key === 'success_rate') value.className = 'score'; cell.append(value); row.append(cell);
    }
    const cell = el('td'), link = el('a', '查看回放 ↗');
    const url = new URL(report.url, location.href);
    if (query || $('outcome').value !== 'all') { const episode = report.episodes.find(matchesEpisode); if (episode) { url.searchParams.set('episode', episode.episode_id); url.searchParams.set('scene', episode.scene_id); url.searchParams.set('repeat', episode.repeat || 1); } }
    link.href = url; link.className = 'table-link'; cell.append(link); row.append(cell); $('runs').append(row);
  }
}
try {
  const response = await fetch('catalog.json'); if (!response.ok) throw new Error('无法读取实验目录'); reports = await response.json();
  for (const key of ['topic', 'model', 'split']) for (const value of [...new Set(reports.map(r => r[key]).filter(Boolean))].sort()) { const option = el('option', value); option.value = value; $(key).append(option); }
  const runs = new Set(reports.map(r => `${r.topic}/${r.run_id}`));
  $('library-stats').textContent = `${runs.size} 个跑次 · ${reports.length} 份报告快照 · 按跑次时间排列`;
  for (const id of ['topic', 'model', 'split', 'outcome', 'from', 'to', 'query', 'versions']) $(id).addEventListener(id === 'query' ? 'input' : 'change', render);
  render();
} catch (error) { $('library-stats').textContent = error.message; $('library-stats').className = 'error'; }
