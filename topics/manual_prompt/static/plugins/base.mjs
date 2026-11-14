export const el = (tag, value, className) => {
  const element = document.createElement(tag);
  if (value !== undefined && value !== null) element.textContent = value;
  if (className) element.className = className;
  return element;
};
export function button(text, action) {
  const element = el('button', text); element.type = 'button'; element.onclick = action; return element;
}
export function textarea(label, value, change, rows = 4) {
  const wrap = el('div'), id = 'field-' + crypto.randomUUID();
  const caption = el('label', label); caption.htmlFor = id;
  const field = el('textarea'); field.id = id; field.setAttribute('aria-label', label);
  field.rows = rows; field.value = value; field.spellcheck = false;
  field.addEventListener('input', () => change(field.value)); wrap.append(caption, field);
  return { wrap, field };
}
export class EditorPlugin {
  mount(root, context) { this.root = root; this.context = context; }
  refresh() {}
}
