import { EditorPlugin, textarea, button, el } from './base.mjs';
export default class PromptEditor extends EditorPlugin {
  mount(root, context) {
    super.mount(root, context);
    const prompt = textarea('完整正文（包含动作历史）', context.draft.prompt.template, value => {
      context.draft.prompt.template = value; context.changed();
    }, 15);
    prompt.field.className = 'prompt-editor';
    const row = el('div', null, 'row');
    row.append(button('恢复基线 prompt', () => { prompt.field.value = context.state.baseline_editor.prompt.template; prompt.field.dispatchEvent(new Event('input')); }));
    root.append(prompt.wrap, row, el('p', '正文中的 {{instruction}} 自动替换为上方本轮指令；{{history}} 自动填入实际最近动作，{{step}} 填入当前步数。动作历史直接在正文中修改：将 {{history}} 改成你要的列表即可。图片说明与图片依次接在正文后。', 'muted'));
  }
}
