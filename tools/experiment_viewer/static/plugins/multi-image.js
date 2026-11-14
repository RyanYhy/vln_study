// Example: a different presentation using the same playback and data contract.
import { render as baseline } from './baseline.js';
import { node } from './common.js';
export const version = 1;
export function render(container, context) {
  const call = context.episode.calls.find(c => c.id === context.selectedCall || c.id === context.step.call_id);
  container.append(node('p', `本次输入 ${call?.images?.length || 0} 张图片，按实际消息顺序展示。`, 'notice'));
  baseline(container, context);
}
