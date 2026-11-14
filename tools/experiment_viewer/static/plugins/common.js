export function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined && text !== null) element.textContent = String(text);
  if (className) element.className = className;
  return element;
}
export function label(text) { return node('p', text, 'panel-label'); }
export function history(values) {
  const element = node('div', null, 'history');
  if (!values) element.append(node('small', '未记录实际输入历史'));
  else if (!values.length) element.append(node('small', '空历史'));
  else for (const value of values) element.append(node('span', value));
  return element;
}
export function images(values, openImage) {
  const element = node('div', null, 'input-gallery');
  values.forEach((item, index) => {
    const figure = node('figure');
    if (item.src) {
      const img = node('img'); img.src = item.src; img.alt = item.label || `Image ${index + 1}`;
      img.loading = 'lazy'; img.tabIndex = 0;
      img.addEventListener('click', () => openImage(img.src, img.alt));
      img.addEventListener('keydown', e => { if (e.key === 'Enter') openImage(img.src, img.alt); });
      figure.append(img);
    } else figure.append(node('p', '图像未记录', 'caption'));
    figure.append(node('figcaption', `${index + 1}. ${item.label || item.slot_id || '输入图像'}`));
    element.append(figure);
  });
  return element;
}
