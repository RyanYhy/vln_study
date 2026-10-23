"""Build a reproducible Chinese report from frozen raw results and verified replay."""
import base64
from collections import Counter
import csv
from datetime import datetime
import hashlib
import html
import io
import json
import math
import os
from pathlib import Path
import statistics

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
import numpy as np
from PIL import Image as PILImage, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SNAPSHOT = json.loads((HERE / 'source_snapshot.json').read_text())
# Keep PDF metadata on the same explicitly zoned date as the source snapshot.
os.environ['SOURCE_DATE_EPOCH'] = str(int(datetime.fromisoformat(SNAPSHOT['captured_at']).timestamp()))
REPLAY = json.loads((HERE / 'replay.json').read_text())
assert SNAPSHOT['source_sha256'] == REPLAY['source_sha256']
assert len(REPLAY['episodes']) == 50 and all(e['verified'] for e in REPLAY['episodes'])
BY_ID = {e['episode_id']: e for e in REPLAY['episodes']}
RUN = ROOT / SNAPSHOT['source_run']

NOTES = {
 1: '到过成功范围但漏停；后段把玻璃门/长桌当作继续前进方向，离开地毯目标区域。',
 4: '楼梯/栏杆附近回绕：累计移动3.89m，净位移0.63m；29次前进中7次几乎不动，最后仍在讨论上楼。',
 7: '直行路径有效，最后进入成功范围；模型始终要求继续前进，成功依赖第50步系统STOP。',
 10: '从目标0.12m处继续直行，错过入口的停止机会；进入范围后有13次模型观察机会仍未停。',
 13: '有明显向目标推进，但20次左转、2次右转占用动作预算；最终距水槽7.02m，路径/阶段选择仍不足。',
 16: '起点窗户误认成终点窗户：只左转两次、没有前进，就宣称到达；忽略转身和经过台球桌的前置步骤。',
 19: '没有完成绕沙发—厨房—楼梯旁拱门的路线；最接近仍11.10m，最后比起点更远，疑似错误走廊/房间。',
 22: '门口受阻仍持续前进：40次前进33次不足2cm；step21–49连续29次几乎不动，却反复说路径通畅。',
 25: '路线方向偏离：终点比起点远4.22m；没有抵达厨房另一端的长木桌，局部对齐未保证全局路线。',
 28: '35/50个导航动作是转向；在墙角/门口反复调整，未能完成出门、经过楼梯和浴室的路径。',
 31: '全程50次前进、零转向；step8–49连续42次移动不足2cm，图像几乎不变，楼梯通行受阻后没有脱困。',
 34: '床/床头柜附近反复纠偏：27次前进13次碰撞或侧滑，23次转向；未能进入另一卧室门口。',
 37: '提前把局部可见的卧室门认成目标位置；停止时仍距目标5.26m，之前有多次贴墙/遮挡和12次前进碰撞。',
 40: '厨房附近持续撞住：49次前进37次不足2cm；step13–49连续37次几乎不动，未完成后续走廊和卧室路线。',
 43: '厨房—餐厅分支选择疑似错误；虽累计移动8.58m，却最终比目标初距多4.11m，未定位到灯旁终点。',
 46: '39/50动作是转向，step22–49连续28次原地转向；墙面/控制面板视野循环，未定位浴室入口。',
 49: '有向目标推进但不充分；39次前进22次碰撞或侧滑，路径效率偏低，最终仍距目标9.59m。',
 52: '34/50动作是转向，最长连续17次；净位移不足1m，厨房/钟表附近方向搜索消耗预算。',
 55: '没有保持厨房—小房间—卧室的阶段顺序；终点比起点远4.65m，表现为走错分支而非单纯漏停。',
 58: '已进入成功范围后仍进行空间纠偏；最终2.81m，靠系统STOP判成功，模型未主动确认终点。',
 61: '浴室/走廊入口严重受阻：26次前进22次不足2cm，累计移动0.72m；转一下再前进的循环未脱困。',
 64: '楼梯任务有推进但没有到平台；最接近4.46m，最终退回5.68m，疑似楼梯方向/分支理解偏差。',
 67: '厨房吧台—餐桌—休息区路线未完成；最接近12.07m，最终比起点远2.03m，局部开阔方向选择偏离目标。',
 70: '入口附近严重受阻：25次前进20次不足2cm，实际累计移动不足1m；多房间任务未真正展开。',
 73: '前进与转向各25次，位置不断调整但路线偏离；最终比起点远4.82m，未落实餐厅—沙发—客厅阶段。',
 76: '走了10.35m但最终距离几乎等于起点；没有识别室外门右转及第二餐区，表现为阶段/分支混淆。',
 79: '浴室出口附近严重受阻：24次前进19次不足2cm，累计移动1.10m，未走到第二个左侧门。',
 82: '持续沿错误路线走远：最终18.69m，比起点远5.54m；右转后的卧室分支或床目标未识别。',
 85: '唯一模型主动STOP并成功的案例；正确识别等待区浅米色沙发及枕头，step28停止。',
 88: '餐桌/多重门口附近路径选择和碰撞影响推进：28次前进15次碰撞或侧滑，未到第二餐区门口。',
 91: '进入卧室后没有正确转入浴室；累计移动7.75m但离目标增加6.93m，是本批走远最明显的案例。',
 94: '有少量接近后又走远；18次左转却未完成走廊尽头卧室门定位，最终比起点远3.34m。',
 97: '曾接近到4.01m但未进3m范围，随后走远到6.11m；厨房转角/目标桌定位不足。',
 100: '接近但没有达到成功阈值：最近3.36m、最终3.66m；转向较多，50步预算结束前未完成台阶/植物附近定位。',
 103: '床和门口附近反复左转；28次前进15次碰撞或侧滑，未定位浴室内厕所，最近仍6.93m。',
 106: '路线推进后最终位于成功范围内；最后仍试图对齐卧室/走廊，STOP由系统触发。',
 109: '楼梯/走廊路线发生回绕：累计移动7.46m，净位移仅0.28m；曾到5.70m后又回到8.25m。',
 112: '把“看见餐桌和椅子”当作“已经进入餐区”；step32提前STOP，仍距目标3.98m，门框附近曾有受阻。',
 115: '将窗帘/亮缝当可穿行出口；36次前进29次不足2cm，step6–28连续23次几乎不动，始终没离开起点附近。',
 118: '提前把当前卧室/门口认成“第二个卧室门口”；最近3.33m后又走远到4.36m，27次左转说明路线阶段可能混淆。',
 121: '从目标0.45m处继续直行；进入范围后有13次模型观察机会仍未停，一直把拱廊方向解释为朝厨房前进。',
 124: '27/50动作是左转，实际累计移动3.97m；卧室—办公室—走廊两次右转的阶段顺序未落实。',
 127: '最终2.93m依靠系统STOP成功，但37次转向且最长连续22次；后期重新要求执行最初180度转身，暴露阶段遗忘。',
 130: '最新补跑无API错误，但未走到楼下左侧门；最终10.70m，比起点远4.64m。旧跑次TURN_LEFT!格式错误另行归档。',
 133: '28/50动作是转向，路线偏离楼梯后的走廊尽头右转目标；最终比起点远4.34m。',
 136: '沿走廊直行有效，最近0.39m；持续前进到第50步仍在1.17m范围内，系统STOP判成功。',
 139: '26次转向、24次前进，拱门/餐桌附近纠偏多；最接近仍12.08m，未完成镜子旁走廊路线。',
 142: '34次前进28次碰撞或侧滑，实际累计移动仅3.31m；虽非完全原地卡住，门口/柜台通行效率明显偏低。',
 145: '25组TURN_RIGHT+MOVE_FORWARD重复，累计右转375度；移动4.60m、净位移1.25m，局部纠偏形成绕圈而非路线推进。',
 148: '34/50动作是转向，16次前进15次碰撞或侧滑，累计移动不足1m；床旁/墙角重复纠偏未能脱困。',
}


def ranges(values):
    values = sorted(set(values))
    groups = []
    for n in values:
        if groups and n == groups[-1][1] + 1:
            groups[-1][1] = n
        else:
            groups.append([n, n])
    return '、'.join(str(a) if a == b else f'{a}–{b}' for a, b in groups) or '—'


DATA = []
for entry in SNAPSHOT['episodes']:
    r = entry['record']
    ep = r['episode_id']
    replay = BY_ID[ep]
    trajectory = replay['trajectory']
    fwd = [t for t in trajectory if t['action'] == 'MOVE_FORWARD']
    stalled = [t for t in fwd if t['displacement_m'] < .02]
    ds = [replay['initial']['distance_to_goal']] + [t['after']['distance_to_goal'] for t in trajectory]
    reached = [t['step'] for t in trajectory if t['after']['distance_to_goal'] < 3]
    calls_in_range = [t for t in entry['turns'] if ds[t['step']] < 3]
    cap = r['total_steps'] == 51
    category = ('系统停止成功' if cap else '主动停止成功') if r['success'] else (
        '提前停止失败' if not cap else '到过目标但漏停' if r['oracle_success'] else '未到目标且耗尽步数')
    turn_count = sum(a.startswith('TURN') for a in r['actions'])
    max_turn = cur_turn = max_stall_run = stall_run = 0
    for t in trajectory:
        cur_turn = cur_turn + 1 if t['action'].startswith('TURN') else 0
        stall_run = stall_run + 1 if t['action'] == 'MOVE_FORWARD' and t['displacement_m'] < .02 else 0
        max_turn, max_stall_run = max(max_turn, cur_turn), max(max_stall_run, stall_run)
    tags = []
    if fwd and len(stalled) / len(fwd) >= .5:
        tags.append('重度前进受阻')
    if max_turn >= 8:
        tags.append('连续原地转向≥8次')
    if turn_count >= .5 * (r['total_steps'] - 1):
        tags.append('转向占导航动作≥50%')
    if r['distance_to_goal'] - ds[0] > 1:
        tags.append('终点比起点远>1m')
    if not r['oracle_success'] and min(ds) < 4:
        tags.append('接近但未进3m范围')
    d = {'episode_id': ep, 'scene_id': r['scene_id'], 'category': category,
         'success': int(r['success']), 'oracle_success': int(r['oracle_success']), 'spl': r['spl'],
         'total_steps': r['total_steps'], 'start_distance_m': ds[0], 'min_distance_m': min(ds),
         'final_distance_m': r['distance_to_goal'], 'first_reach_after_step': reached[0] if reached else None,
         'last_reach_after_step': reached[-1] if reached else None,
         'in_range_after_steps': ranges(reached), 'in_range_model_calls': len(calls_in_range),
         'forward_count': len(fwd), 'turn_count': turn_count, 'stalled_forward_count': len(stalled),
         'stalled_forward_fraction': len(stalled) / len(fwd) if fwd else 0,
         'collision_forward_count': sum(t['collision'] for t in fwd),
         'max_stationary_forward_run': max_stall_run, 'max_consecutive_turns': max_turn,
         'path_length_m': sum(t['displacement_m'] for t in trajectory),
         'net_displacement_m': float(np.linalg.norm(np.array(trajectory[-1]['after']['position']) - replay['initial']['position'])),
         'saved_model_turns': len(entry['turns']), 'execution_status': r['execution_status'],
         'diagnostic_tags': '；'.join(tags), 'analysis': NOTES[ep], 'instruction': r['instruction'],
         'entry': entry, 'replay': replay}
    DATA.append(d)

BY_EP = {d['episode_id']: d for d in DATA}
CATEGORIES = Counter(d['category'] for d in DATA)
assert CATEGORIES == {'主动停止成功': 1, '系统停止成功': 5, '提前停止失败': 4, '到过目标但漏停': 3, '未到目标且耗尽步数': 37}
assert sum(d['success'] for d in DATA) / 50 == SNAPSHOT['summary']['success_rate']
assert math.isclose(statistics.mean(d['spl'] for d in DATA), SNAPSHOT['summary']['avg_spl'])
assert math.isclose(statistics.mean(d['final_distance_m'] for d in DATA), SNAPSHOT['summary']['avg_distance_to_goal'])

with (HERE / 'episodes_analysis.csv').open('w', encoding='utf-8-sig', newline='') as f:
    cols = [k for k in DATA[0] if k not in ('entry', 'replay')]
    w = csv.DictWriter(f, fieldnames=cols)
    w.writeheader()
    w.writerows({k: d[k] for k in cols} for d in DATA)
with (HERE / 'steps_replay.csv').open('w', encoding='utf-8-sig', newline='') as f:
    cols = ['episode_id', 'step', 'action', 'distance_before_m', 'distance_after_m', 'displacement_m', 'collision', 'in_success_range_after', 'x', 'y', 'z']
    w = csv.DictWriter(f, fieldnames=cols)
    w.writeheader()
    for d in DATA:
        for t in d['replay']['trajectory']:
            w.writerow({'episode_id': d['episode_id'], 'step': t['step'], 'action': t['action'],
                        'distance_before_m': t['before']['distance_to_goal'], 'distance_after_m': t['after']['distance_to_goal'],
                        'displacement_m': t['displacement_m'], 'collision': t['collision'],
                        'in_success_range_after': t['after']['distance_to_goal'] < 3,
                        **dict(zip(['x', 'y', 'z'], t['after']['position']))})

font = FontProperties(fname=str(ROOT / 'assets/fonts/SourceHanSansSC-Regular.otf'))
plt.rcParams['font.family'] = font.get_name()
from matplotlib import font_manager
if hasattr(font_manager.fontManager, 'addfont'):
    font_manager.fontManager.addfont(str(ROOT / 'assets/fonts/SourceHanSansSC-Regular.otf'))
else:
    font_manager.fontManager.ttflist.append(font_manager.FontEntry(
        fname=str(ROOT / 'assets/fonts/SourceHanSansSC-Regular.otf'), name=font.get_name()))
plt.rcParams['axes.unicode_minus'] = False
plt.rcParams['font.size'] = 11

fig, axes = plt.subplots(1, 2, figsize=(13, 4.5), constrained_layout=True)
labels = ['主动停止成功', '系统停止成功', '提前停止失败', '到过目标但漏停', '未到目标且耗尽步数']
palette = ['#15803d', '#65a30d', '#c2410c', '#7c3aed', '#64748b']
axes[0].barh(labels[::-1], [CATEGORIES[x] for x in labels[::-1]], color=palette[::-1])
for i, label in enumerate(labels[::-1]):
    axes[0].text(CATEGORIES[label] + .3, i, f'{CATEGORIES[label]} ({CATEGORIES[label]/50:.0%})', va='center')
axes[0].set_xlim(0, 43)
axes[0].set_title('50个episode的互斥结果分类')
axes[0].set_xlabel('episode数量')
for label, color in zip(labels, palette):
    ds = [d for d in DATA if d['category'] == label]
    axes[1].scatter([d['min_distance_m'] for d in ds], [d['final_distance_m'] for d in ds], c=color, label=label, s=45)
for ep in [1, 10, 16, 100, 112, 118, 121]:
    d = BY_EP[ep]
    axes[1].annotate(str(ep), (d['min_distance_m'], d['final_distance_m']), xytext=(5, 4), textcoords='offset points', fontsize=9)
axes[1].axvline(3, ls='--', c='#94a3b8')
axes[1].axhline(3, ls='--', c='#94a3b8')
axes[1].set(xlabel='途中最小目标距离（m）', ylabel='停止时目标距离（m）', title='左上区域：到过成功范围但最终没停对')
axes[1].legend(fontsize=8, loc='lower right')
fig.savefig(HERE / 'overview.png', dpi=180)
plt.close(fig)

fig, axes = plt.subplots(3, 1, figsize=(11, 9), constrained_layout=True)
for ax, ep in zip(axes, [1, 10, 121]):
    d = BY_EP[ep]
    ds = [d['replay']['initial']['distance_to_goal']] + [t['after']['distance_to_goal'] for t in d['replay']['trajectory']]
    ax.plot(range(len(ds)), ds, lw=2, color='#2563eb')
    ax.axhspan(0, 3, color='#dcfce7', alpha=.6)
    ax.axhline(3, ls='--', c='#15803d', label='成功阈值：严格小于3m')
    call_steps = [t['step'] for t in d['entry']['turns'] if ds[t['step']] < 3]
    ax.scatter(call_steps, [ds[s] for s in call_steps], c='#ea580c', s=22, label='范围内仍请求了模型')
    ax.set_title(f'EP {ep}：最近 {d["min_distance_m"]:.3f}m → 最终 {d["final_distance_m"]:.3f}m；范围内观察 {len(call_steps)}次')
    ax.set_ylabel('目标距离（m）')
    ax.set_xlim(0, 51)
    ax.legend(fontsize=9)
axes[-1].set_xlabel('已执行动作数（state 0是起点；与日志step编号相差1）')
fig.savefig(HERE / 'missed_stop_distances.png', dpi=180)
plt.close(fig)

# Evidence montage: before first in-range observation / closest / last frame.
pilfont = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 17)
sheet = PILImage.new('RGB', (960, 630), 'white')
draw = ImageDraw.Draw(sheet)
for row, ep in enumerate([1, 10, 121]):
    d = BY_EP[ep]
    states = [d['replay']['initial']] + [t['after'] for t in d['replay']['trajectory']]
    first_call = next(t['step'] for t in d['entry']['turns'] if states[t['step']]['distance_to_goal'] < 3)
    closest = min(range(51), key=lambda i: states[i]['distance_to_goal'])
    for col, st in enumerate([first_call, closest, 50]):
        p = RUN / 'episodes' / f'{d["scene_id"]}_{ep}' / 'steps' / f'step_{st:03d}' / 'frame.jpg'
        im = PILImage.open(p).crop((0, 0, 640, 480)).resize((256, 192))
        sheet.paste(im, (col * 320, row * 210 + 18))
        draw.text((col * 320, row * 210), f'EP {ep} / step {st} / {states[st]["distance_to_goal"]:.2f}m', font=pilfont, fill='black')
sheet.save(HERE / 'missed_stop_examples.jpg', quality=92)

SECTIONS = []
def heading(text, level=2): SECTIONS.append(('heading', text, level))
def paragraph(text): SECTIONS.append(('paragraph', text))
def table(headers, rows, widths=None): SECTIONS.append(('table', headers, rows, widths))
def picture(filename, caption): SECTIONS.append(('image', filename, caption))

heading('New Baseline：50个episode原始数据分析报告', 1)
paragraph(f'跑次：{RUN.name}；数据快照：{SNAPSHOT["captured_at"]}（北京时间）；模型：qwen3-vl-plus；val_unseen；每个任务组三条指令只取第一条。')
paragraph('结论：当前50个episode均已正常完成，6个导航成功、44个导航失败。主要问题是路线/阶段跟踪不足、受阻后重复动作及停止判断失准。成功6个中仅EP85主动STOP；其余5个成功依靠50步上限强制STOP。3个失败到过成功范围但继续走开，4个失败提前主动STOP，37个失败从未进入成功范围并耗尽步数。')

heading('1. 数据口径与验证方法')
paragraph('本报告分析最新补跑后的有效结果：episodes.jsonl 50行、50个唯一episode，execution_status均为completed、api_failures均为0。EP130旧的9步格式错误跑次保留在attempts/，没有重复计入本次50条结果。EP115另有一个0步中断历史，也不计入当前结果。')
paragraph('成功条件来自config/vln_r2r.yaml与本地Habitat代码：执行STOP且到目标的可行路径距离严格小于3.0m；oracle_success=1表示途中至少一次进入该范围，并不表示精确经过目标坐标，也不保证完成全部指令。早停定义为模型在50个导航动作前主动STOP且success=0。51个total_steps表示50个导航动作加1个系统STOP；不能把这种STOP算作模型主动停止。')
paragraph('逐条检查了汇总指标、episode_summary.json、全部1217条保存的模型调用回复及关键图像。另用保存动作做无模型调用的CPU离线回放，恢复位置、逐步距离、碰撞和移动量；为无渲染环境加载静态碰撞网格并按原半径/高度构建navmesh。50条回放的success、SPL、oracle_success和最终距离均与原记录完全相等（最大误差0）。回放轨迹是恢复诊断数据，不是原始运行时保存的逐步坐标。')
paragraph('日志step从0计数。表中“进入范围step”指执行该编号动作之后的状态；图中横轴为已执行动作数，比日志编号加1。前进受阻定义为MOVE_FORWARD后3D位置变化小于0.02m；重度受阻指至少一半前进动作满足该条件。碰撞可能伴随侧滑和部分前进，因此不能把collision直接等同于完全卡住。失败机制说明中，“疑似/可能”是结合回复、图像和轨迹的解释，不是人工标注的因果证明。')

heading('2. 总体指标与结果分布')
table(['指标', '结果'], [
 ['正常完成 / 预期', '50 / 50（100%）'], ['导航成功 / 失败', '6 / 44（12% / 88%）'],
 ['Oracle Success', '9 / 50（18%）'], ['平均SPL', f'{SNAPSHOT["summary"]["avg_spl"]:.6f}'],
 ['平均终点距离', f'{SNAPSHOT["summary"]["avg_distance_to_goal"]:.3f}m'],
 ['平均执行步数', f'{statistics.mean(d["total_steps"] for d in DATA):.2f}（含STOP）'],
 ['系统50步强制停止', '45 / 50（90%）；其中成功5、失败40'],
 ['模型主动停止', '5 / 50（10%）；其中成功1、失败4'],
 ['范围内漏停损失', '3个episode，SR相对同轨迹Oracle上限少6个百分点'],
 ['当前有效记录API/无效动作错误', '0；旧EP130错误已由补跑替换'],
 ['保存的模型调用回复', '1217条；不代表包括HTTP重试在内的请求总数'],
], [230, 470])
table(['互斥分类', '数量', 'episode编号'], [
 [label, str(CATEGORIES[label]), '、'.join(str(d['episode_id']) for d in DATA if d['category'] == label)] for label in labels
], [140, 45, 515])
picture('overview.png', '左：互斥分类；右：途中最近距离与停止时距离，虚线为3m。')
paragraph('同一条已保存轨迹上，如果用真实目标距离选择理想停止时刻，最多能把9个Oracle成功转成成功，即18%。这只是评估上界，不是可部署策略，也不能证明只修STOP就一定能提升到18%；仍有41条轨迹未到成功范围，需要改善导航本身。')

heading('3. 成功的是哪6个episode')
table(['EP', '场景', '步数', '最近/最终距离m', 'SPL', '停止来源', '进入范围后step'], [
 [str(d['episode_id']), d['scene_id'], str(d['total_steps']), f'{d["min_distance_m"]:.3f} / {d["final_distance_m"]:.3f}', f'{d["spl"]:.3f}', '模型主动' if d['category']=='主动停止成功' else '系统上限', d['in_range_after_steps']]
 for d in DATA if d['success']
], [35, 110, 40, 140, 50, 85, 240])
paragraph('EP85（29步、2.52m）是最完整的停止判断正例：模型识别“浅米色沙发和多个枕头”，主动停止。EP7、58、106、127、136最后的模型回复仍要求移动或转向，随后被系统强制STOP。因此这些指标成功不能直接证明模型掌握了终点确认。EP127最近也仅2.93m，且有22次连续转向，属于阈值范围内的指标成功，路径语义仍有明显问题。')
picture('successful.jpg', '成功episode的起点、中段、停止前图像；5/6成功来自系统停止。')

heading('4. 哪些是提前停止')
table(['EP', 'STOP日志step / 总步数', '最近/最终距离m', '原始回复和判断'], [
 ['16', '2 / 3', '8.607 / 8.607', '只转左两次，没有前进；看到窗户即判断“stop by the window已达成”。忽略先转身、经过台球桌。'],
 ['37', '36 / 37', '5.200 / 5.260', '宣称已站在卧室门口；最终图像仍大面积贴墙，仅局部可见卧室/床。可能选错门或未真正走到目标门。'],
 ['112', '32 / 33', '3.978 / 3.978', '看见餐桌和椅子就称已到餐区；此前有门框受阻，视觉可见不等于进入目标位置。'],
 ['118', '48 / 49', '3.329 / 4.362', '宣称已进入第二卧室门口；实际曾更接近后又走远。可能混淆第一/第二卧室或门口位置。'],
], [35, 100, 110, 455])
paragraph('共同模式：以“看到目标类型”代替“按顺序完成路线并到达目标位置”。EP16是最明显的同类物体误认；EP112是可见性与到达混淆；EP118可能涉及第二个门/第二个房间的计数记忆。EP118虽然只差2个导航动作就到上限，仍属于模型主动早停，而非系统停止。延长预算本身不会挽救已经主动STOP的病例。')
picture('early_stop.jpg', '4个早停失败的起点、中段和停止前图像。')

heading('5. 哪些到过成功范围却没有停下来')
table(['EP', '首次进入/最后在范围的动作step', '最近距离 / 对应动作step', '范围内模型观察次数', '最终距离m'], [
 [str(ep), BY_EP[ep]['in_range_after_steps'], f'{BY_EP[ep]["min_distance_m"]:.3f} / {min(BY_EP[ep]["replay"]["trajectory"], key=lambda t:t["after"]["distance_to_goal"])["step"]}', str(BY_EP[ep]['in_range_model_calls']), f'{BY_EP[ep]["final_distance_m"]:.3f}']
 for ep in [1,10,121]
], [35, 235, 150, 130, 150])
paragraph('EP1：step39执行后进入范围，step41执行后最近2.868m；step47执行后离开，最终3.373m。范围内的4次模型观察（step40、42、44、46）仍在对齐长桌/玻璃门并前进。它是轻微越过3m边界的漏停，不能表述为精确经过目标坐标。')
paragraph('EP10：step16执行后进入范围，step27执行后最近0.115m；step43执行后离开，最终4.333m。在step28看到的状态已离目标约0.12m，原始回复仍说“路径对称、前方开阔”，输出两次MOVE_FORWARD。范围内有13次模型观察，远多于一次两动作批次的观察间隔。')
paragraph('EP121：step15执行后进入范围，step27执行后最近0.454m；step40执行后离开，最终5.475m。step28回复继续将对称拱廊解释成“朝厨房前进”；范围内13次观察均未STOP。指令后半段“左转、离开厨房并停止”缺少阶段确认。')
paragraph('共同模式：局部通道对齐和“前方可走”压过了到达判断；模型反复把已经走过的路线阶段解释成尚未完成。全部3条都在范围内多次收到新图像，所以漏停不能主要归因于单次执行2动作导致没有观察到成功点。')
picture('missed_stop_distances.png', '3条漏停轨迹的逐步距离曲线；橙点是在成功范围内仍请求模型的时刻。')
picture('missed_stop_examples.jpg', '3条漏停轨迹：首次范围内模型观察、最近点、最终停止位置。')

heading('6. 共同失败模式：受阻、转向循环和路线阶段混淆')
heavy = [d for d in DATA if d['forward_count'] and d['stalled_forward_fraction'] >= .5]
table(['重度受阻EP', '几乎不动 / 前进次数', '实际累计移动m', '最长连续受阻前进次数', '最终距离m'], [
 [str(d['episode_id']), f'{d["stalled_forward_count"]}/{d["forward_count"]}', f'{d["path_length_m"]:.3f}', str(d['max_stationary_forward_run']), f'{d["final_distance_m"]:.3f}'] for d in heavy
], [100, 175, 140, 170, 115])
paragraph('7个重度受阻episode：22、31、40、61、70、79、115，全部失败。全批1485次MOVE_FORWARD中253次移动不足2cm（17.0%），620次被标为碰撞（41.8%，可能仍有侧滑）。EP31从step8起42次连续无效前进；EP40从step13起37次；EP115把窗帘亮缝当出口，step6–28连续23次无效前进。EP61、70、79则在“转向一次＋前进一次”循环中反复受阻。')
paragraph('重要输入限制：policy.py每轮只给当前一张RGB图和最近10个动作，没有历史图像、实际位移、碰撞结果或独立路线进度状态。虽然提示词要求“连续前进图像没变化就转向”，模型无法直接比较上一轮图像。因此重复说“路径通畅”不是可靠的运动成功反馈。已有模拟器碰撞指标可以用于脱困，但当前未输入模型。')
turnloops = [d for d in DATA if d['max_consecutive_turns'] >= 8]
table(['连续转向≥8次的EP', '总转向次数', '最长连续转向', '结果'], [
 [str(d['episode_id']), str(d['turn_count']), str(d['max_consecutive_turns']), d['category']] for d in turnloops
], [180, 120, 160, 240])
paragraph('8条出现至少8次连续原地转向，其中7条失败，EP127虽指标成功也有22次连续转向。EP46在step22–49连续28次转向，几乎只围绕墙面寻找开口；EP145没有长连续转向，却25次重复右转＋前进，累计转375度，形成绕圈。EP109累计移动7.46m而净位移仅0.28m，体现路线回绕。转向次数本身不能证明失败原因，需结合轨迹与原始图像。')
paragraph('14条失败的最终距离比起点增加超过1m：25、28、31、43、55、67、73、82、91、94、130、133、142、145。EP91增加6.93m、EP82增加5.54m，是明显走远病例。EP100最近3.36m、EP118最近3.33m、EP112最近3.98m是未进入3m范围的近失误，应与“到过目标但漏停”分开。')
paragraph('提示词将强制空间对齐放在首位，却没有显式保存“当前执行第几个子指令、已经经过哪个门/房间”。原始回复中，EP127到step49仍重新要求最初的180度转身；EP10/121贴近目标时仍认为要继续进入目标区域；EP16直接跳过前置路径。这共同支持“阶段跟踪不足”的解释。单轮两动作批次里常含TURN+FORWARD，前进发生在转向后的新图像尚未观察时，也会放大局部纠偏错误，但本报告未用对照实验量化该影响。')
picture('failure_examples.jpg', 'EP31持续受阻、EP46原地转向、EP115窗帘误判、EP145右转前进绕圈的图像证据。')

heading('7. 场景差异与输出格式')
scene_rows = []
for scene in sorted({d['scene_id'] for d in DATA}):
    ds = [d for d in DATA if d['scene_id'] == scene]
    scene_rows.append([scene, str(len(ds)), f'{sum(d["success"] for d in ds)}/{len(ds)}', str(sum(d['oracle_success'] for d in ds)), f'{statistics.mean(d["final_distance_m"] for d in ds):.2f}', '、'.join(str(d['episode_id']) for d in ds if d['success']) or '—'])
table(['场景', '样本数', '成功/总数', 'Oracle个数', '平均终距m', '成功EP'], scene_rows, [155, 60, 105, 100, 130, 150])
paragraph('zsNo4HB9uLZ成功2/12，TbHJrupSAjP成功2/7；2azQ1b91cZZ为0/11但有2条Oracle成功，凸显漏停/阶段问题；QUCTc6BB5sX为0/9且无Oracle成功，导航路径问题更突出。场景样本少、任务长度与指令复杂度不同，不能据此断言场景本身具有普遍难度排序。')
paragraph('当前1217条保存回复中1206条按JSON解析，11条由正则兜底恢复，涉及EP25、40、58、73、76、91、118；常见问题是多写一个右花括号。兜底仍恢复有效动作，因此最新记录没有API错误。旧EP130的TURN_LEFT!被转成STOP确实是格式问题，但最新EP130已重跑到51步仍失败，不能用旧格式问题解释当前44个导航失败。')

heading('8. 建议的改进与下一轮验证')
table(['优先级', '改进', '对应证据与验证'], [
 ['P0', '在评估输出中直接保存逐步位置、距离、碰撞、位移、停止来源及最小距离。', '本次需要离线重建；下一轮可直接统计卡住、漏停、回绕，并保留原始动作/回复。'],
 ['P1', '维护明确的子指令进度与已经过的门/房间，STOP前确认终点类型和已完成路径。', '重点复测早停16/37/112/118、漏停1/10/121与阶段重置127；记录SR、OSR及主动STOP成功率。'],
 ['P1', '提供前一轮图像/近期多帧以及实际前进成功或碰撞反馈，连续受阻时触发脱困。', '复测22/31/40/61/70/79/115；评价无效前进占比和最长受阻段，不只看最终success。'],
 ['P2', '转向后先观察再决定前进；识别周期性转向与右转前进绕圈，保留有限方向记忆。', '复测46/52/109/145/148；与当前2动作批次做对照，检查是否改善而非仅变慢。'],
 ['P2', '把步数上限作为单独实验变量，比较50与100/150步。', '当前90%由上限停止，但卡住和错路会浪费更长预算；需同时比较距离改善与重复动作。'],
 ['P2', '对无效动作做明确校验、受控清洗或重请求；保留STOP的来源。', '旧130说明标点会触发STOP；不要让格式失败被当作模型主动完成。'],
], [55, 310, 335])
paragraph('以上均为待验证建议，本次未修改策略或调用模型重评。调试图中真实目标距离和Oracle信息仅用于离线评估；把这些真实终点信息直接用于在线STOP会改变任务设定，不能当作正常策略改进。当前数据只支持解释性假设，具体提升需保持同一50条指令和环境做对照，并报告重复运行波动。')

heading('9. 50个episode逐条报表')
paragraph('表内“受阻F”是移动不足2cm的前进次数/总前进次数；最近距离来自已验证回放；分析为观测证据与可能原因。全部记录当前均正常completed。')
table(['EP', '分类', '步数', '最近m', '最终m', '受阻F', '主要观察/可能原因'], [
 [str(d['episode_id']), d['category'], str(d['total_steps']), f'{d["min_distance_m"]:.2f}', f'{d["final_distance_m"]:.2f}', f'{d["stalled_forward_count"]}/{d["forward_count"]}', d['analysis']]
 for d in DATA
], [30, 100, 35, 45, 45, 50, 395])

heading('10. 数据文件与复核方式')
paragraph('episodes_analysis.csv：50条可筛选明细，包括开始/最小/最终距离、进入范围步号、前进/转向/受阻/碰撞计数、路线长度、净位移、原始指令与分析。steps_replay.csv：2446条逐步回放记录。source_snapshot.json：本次50条原始指标与1217条回复的冻结快照；replay.json：恢复轨迹和原始指标对照误差。')
paragraph(f'源episodes.jsonl SHA256：{SNAPSHOT["source_sha256"]}。报告生成前已冻结数据；之后如再次强制重跑，本报告不自动改变。复现：在仓库根目录运行 python docs/analyses/2026-10-13_new_baseline_50/replay_actions.py，再运行 python3 docs/analyses/2026-10-13_new_baseline_50/build_report.py。回放不调用模型接口。')


def plain_md_table(headers, rows):
    escape = lambda x: str(x).replace('|', '\\|').replace('\n', ' ')
    return '\n'.join(['| ' + ' | '.join(map(escape, headers)) + ' |', '| ' + ' | '.join(['---'] * len(headers)) + ' |'] + ['| ' + ' | '.join(map(escape, row)) + ' |' for row in rows])


md = []
web = []
pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
body = ParagraphStyle('BodyCN', fontName='STSong-Light', fontSize=10, leading=16, spaceAfter=10, wordWrap='CJK')
small = ParagraphStyle('SmallCN', parent=body, fontSize=8, leading=12, spaceAfter=0)
h1 = ParagraphStyle('TitleCN', parent=body, fontSize=21, leading=28, spaceAfter=16)
h2 = ParagraphStyle('HeadingCN', parent=body, fontSize=15, leading=21, spaceBefore=14, spaceAfter=10, keepWithNext=True)
story = []
for item in SECTIONS:
    kind = item[0]
    if kind == 'heading':
        _, text, level = item
        md.append('#' * level + ' ' + text)
        web.append(f'<h{level}>{html.escape(text)}</h{level}>')
        story.append(Paragraph(html.escape(text), h1 if level == 1 else h2))
    elif kind == 'paragraph':
        text = item[1]
        md.append(text)
        web.append(f'<p>{html.escape(text)}</p>')
        story.append(Paragraph(html.escape(text), body))
    elif kind == 'table':
        _, headers, rows, widths = item
        md.append(plain_md_table(headers, rows))
        web.append('<div class="table-wrap"><table><thead><tr>' + ''.join(f'<th>{html.escape(str(x))}</th>' for x in headers) + '</tr></thead><tbody>' + ''.join('<tr>' + ''.join(f'<td>{html.escape(str(x))}</td>' for x in row) + '</tr>' for row in rows) + '</tbody></table></div>')
        cells = [[Paragraph(html.escape(str(c)), small) for c in row] for row in [headers] + rows]
        pt = Table(cells, colWidths=widths, repeatRows=1, hAlign='LEFT')
        pt.setStyle(TableStyle([('BACKGROUND', (0,0),(-1,0),colors.HexColor('#dbeafe')), ('VALIGN',(0,0),(-1,-1),'TOP'), ('GRID',(0,0),(-1,-1),.3,colors.HexColor('#cbd5e1')), ('LEFTPADDING',(0,0),(-1,-1),5), ('RIGHTPADDING',(0,0),(-1,-1),5), ('TOPPADDING',(0,0),(-1,-1),5), ('BOTTOMPADDING',(0,0),(-1,-1),5)]))
        story += [pt, Spacer(1, 10)]
    elif kind == 'image':
        _, filename, caption = item
        md.append(f'![{caption}]({filename})\n\n{caption}')
        mime = 'image/png' if filename.endswith('.png') else 'image/jpeg'
        encoded = base64.b64encode((HERE / filename).read_bytes()).decode()
        web.append(f'<figure><img src="data:{mime};base64,{encoded}" alt="{html.escape(caption)}"><figcaption>{html.escape(caption)}</figcaption></figure>')
        w, h = PILImage.open(HERE / filename).size
        scale = min(700 / w, 405 / h)
        story += [Image(str(HERE / filename), width=w*scale, height=h*scale), Paragraph(html.escape(caption), small), Spacer(1,12)]

# Detailed original-evidence appendix links current files and embeds frozen text.
md.append('## 附录：逐条指令、停止依据与原始数据链接')
web.append('<h2>附录：逐条指令、停止依据与原始数据链接</h2><p>点击episode展开原始指令、最后回复及关键证据；下列文本取自冻结快照。</p>')
for d in DATA:
    ep = d['episode_id']
    folder = RUN / 'episodes' / f'{d["scene_id"]}_{ep}'
    last = d['entry']['turns'][-1]
    link = os.path.relpath(folder / 'episode_summary.json', HERE)
    turn_link = os.path.relpath(ROOT / last['source'], HERE)
    selected = []
    if ep in [1,10,121]:
        closest = min(d['entry']['turns'], key=lambda t:d['replay']['trajectory'][t['step']]['before']['distance_to_goal'])
        selected.append(closest)
    if ep in [16,37,85,112,118,127,31,40,115,145]:
        selected.append(last)
    md.append(f'### EP {ep} · {d["category"]}\n\n指令：{d["instruction"].strip()}\n\n判断：{d["analysis"]}\n\n最后模型调用：step{last["step"]}，{", ".join(last["actions"])}。回复理由：{last["reason"] or "正则兜底未保留reason；见原始回复。"}\n\n[episode_summary.json]({link}) · [最后原始回复]({turn_link})')
    web.append(f'<details><summary>EP {ep} · {html.escape(d["category"])} · 最近{d["min_distance_m"]:.2f}m / 最终{d["final_distance_m"]:.2f}m</summary><p><b>指令：</b>{html.escape(d["instruction"])}</p><p><b>判断：</b>{html.escape(d["analysis"])}</p><p><b>最后模型调用：</b>step{last["step"]} {html.escape(str(last["actions"]))}</p><p>{html.escape(last["reason"] or "正则兜底未保留reason；见原始回复。")}</p><p><a href="{link}">episode_summary.json</a> · <a href="{turn_link}">最后原始回复</a></p>')
    for t in selected:
        dist = d['replay']['trajectory'][t['step']]['before']['distance_to_goal']
        raw_link = os.path.relpath(ROOT / t['source'], HERE)
        raw = t['raw_response']['choices'][0]['message']['content']
        md.append(f'关键原始证据：step{t["step"]}模型观察时距目标{dist:.3f}m；[回复文件]({raw_link})。\n\n```json\n{raw}\n```')
        web.append(f'<p><b>关键证据：</b>step{t["step"]}，观察时距离{dist:.3f}m。<a href="{raw_link}">原始文件</a></p><pre>{html.escape(raw)}</pre>')
    web.append('</details>')
(HERE / 'report.md').write_text('\n\n'.join(md) + '\n')
css = 'body{font-family:system-ui,"Noto Sans CJK SC",sans-serif;color:#172033;max-width:1200px;margin:auto;padding:32px;line-height:1.7;background:#f8fafc}h1{font-size:30px}h2{margin-top:36px;color:#0f3d78}p{margin:12px 0}table{border-collapse:collapse;width:100%;font-size:14px;background:white}th,td{padding:10px;border:1px solid #cbd5e1;text-align:left;vertical-align:top}th{background:#dbeafe}.table-wrap{overflow:auto}figure{margin:24px 0}img{max-width:100%;display:block;max-height:1100px}figcaption{font-size:13px;color:#475569}details{background:white;padding:14px;margin:8px 0;border:1px solid #cbd5e1;border-radius:8px}summary{cursor:pointer;font-weight:600}pre{white-space:pre-wrap;word-break:break-word;background:#f1f5f9;padding:12px;font-size:13px}a{color:#2563eb}@media print{body{background:white;padding:0}details{break-inside:avoid}thead{display:table-header-group}}'
(HERE / 'report.html').write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>50个episode原始数据分析</title><style>' + css + '</style><body>' + '\n'.join(web) + '</body></html>')


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont('STSong-Light', 8)
    canvas.drawString(35, 18, '2026-10-13 New Baseline | 50 episodes | 原始数据与验证回放')
    canvas.drawRightString(806, 18, str(doc.page))
    canvas.restoreState()


pdf = SimpleDocTemplate(str(HERE / 'report.pdf'), pagesize=landscape(A4), leftMargin=35, rightMargin=35,
                        topMargin=30, bottomMargin=32, title='New Baseline 50个episode原始数据分析报告', author='Codex')
pdf.build(story, onFirstPage=footer, onLaterPages=footer)
(HERE / 'analysis.json').write_text(json.dumps({'source_sha256': SNAPSHOT['source_sha256'], 'categories': dict(CATEGORIES), 'episodes': [{k:v for k,v in d.items() if k not in ('entry','replay')} for d in DATA]}, ensure_ascii=False, indent=2) + '\n')
print('Report files:', ', '.join(p.name for p in HERE.iterdir() if p.suffix in ('.md','.html','.pdf','.csv','.png')))
print('Episodes:', len(DATA), 'steps:', sum(d['total_steps'] for d in DATA), 'categories:', dict(CATEGORIES))
