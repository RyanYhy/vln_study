import { EditorPlugin, textarea, button, el } from './base.mjs';
export default class InstructionEditor extends EditorPlugin {
  mount(root, context) {
    super.mount(root, context);
    const input = textarea('本轮 instruction', context.draft.instruction.text, value => {
      context.draft.instruction.text = value; context.changed();
    });
    const row = el('div', null, 'row');
    row.append(button('恢复数据集原文', () => { input.field.value = context.state.original_instruction; input.field.dispatchEvent(new Event('input')); }));
    root.append(input.wrap, row, el('p', '在完整 prompt 中使用 {{instruction}} 引用此处。', 'muted'));
  }
}
