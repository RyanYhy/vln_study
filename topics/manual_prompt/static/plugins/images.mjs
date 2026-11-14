import { EditorPlugin, el, button, textarea } from './base.mjs';
export default class ImagesEditor extends EditorPlugin {
  mount(root, context) {
    super.mount(root, context);
    root.append(el('p', '点击来源图加入输入。每张图与说明绑定，向上 / 向下移动时一起换序；模型按相同顺序接收。', 'muted'));
    this.catalog = el('div', null, 'asset-grid'); this.cards = el('div');
    const uploadLabel = el('label', '添加上传的参考图片（JPEG / PNG / WebP，最多 6 MB）');
    const upload = el('input'); upload.type = 'file'; upload.accept = 'image/jpeg,image/png,image/webp';
    upload.setAttribute('aria-label', '上传参考图片');
    upload.onchange = async () => {
      const file = upload.files[0]; if (!file) return;
      try {
        if (file.size > 6000000) throw Error('图片最多 6 MB');
        const dataUrl = await new Promise((resolve, reject) => {
          const reader = new FileReader(); reader.onload = () => resolve(reader.result); reader.onerror = reject; reader.readAsDataURL(file);
        });
        await context.upload(dataUrl, file.name); upload.value = '';
      } catch (error) { context.error(error.message); }
    };
    const sources=el('details');sources.append(el('summary','添加历史图片或上传图片'),this.catalog,uploadLabel,upload);
    root.append(this.cards,sources); this.refresh(); this.renderCards();
  }
  refresh() {
    const context = this.context, signature = context.state.assets.map(asset => asset.id).join(',');
    if (signature === this.catalogSignature) return; this.catalogSignature = signature;
    this.catalog.replaceChildren();
    for (const asset of context.state.assets) {
      const add = button('', () => {
        if (context.draft.images.items.length >= 24) { context.error('每轮最多 24 张图片'); return; }
        context.draft.images.items.push({asset_id:asset.id, description:asset.source_kind === 'observation'
          ? (asset.id === context.state.current_asset ? 'Current first-person observation.' : 'Historical first-person observation from the traversed route.')
          : 'User-provided reference image.'});
        this.renderCards(); context.changed();
      });
      add.className = 'asset-button'; add.setAttribute('aria-label', '加入图片 ' + asset.id);
      const image = el('img'); image.src = context.assetUrl(asset.id); image.alt = asset.id;
      add.append(image, el('small', asset.source_kind === 'observation' ? 'step '+asset.step+(asset.id===context.state.current_asset?' · 当前':' · 已经过') : (asset.source_kind==='replay_input'?'源请求 · ':'上传 · ')+asset.name));
      this.catalog.append(add);
    }
  }
  renderCards() {
    const context = this.context; this.cards.replaceChildren();
    if (!context.draft.images.items.length) this.cards.append(el('p', '本轮不发送图片。点击上方来源图可添加。', 'empty-input'));
    context.draft.images.items.forEach((item, index) => {
      const card = el('div', null, 'image-card'), image = el('img');
      image.src = context.assetUrl(item.asset_id); image.alt = 'Image '+(index+1);
      const body = el('div'); body.append(el('p', 'Image '+(index+1)+' · '+item.asset_id, 'mono'));
      const description = textarea('给模型的图片含义说明', item.description, value => { item.description=value; context.changed(); }, 2);
      const controls = el('div', null, 'row');
      const move = offset => {
        const target=index+offset, items=context.draft.images.items;
        if(target<0 || target>=items.length) return;
        [items[index],items[target]]=[items[target],items[index]]; this.renderCards(); context.changed();
      };
      const up=button('上移',()=>move(-1)), down=button('下移',()=>move(1));
      up.disabled=index===0; down.disabled=index===context.draft.images.items.length-1;
      controls.append(up,down,button('移除',()=>{context.draft.images.items.splice(index,1);this.renderCards();context.changed();}));
      body.append(description.wrap,controls);card.append(image,body);this.cards.append(card);
    });
  }
}
