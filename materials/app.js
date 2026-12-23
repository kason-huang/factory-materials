'use strict';
const $ = selector => document.querySelector(selector);
const dialog = $('dialog'), form = $('#editor'), save = $('#save');
let materials = [], locations = [], tab = 'locations', submit, busy = false;
const path = (resource, code) => '/' + resource + '/' + encodeURIComponent(code);
const option = (label, value) => new Option(label, value);

async function api(url, method = 'GET', body) {
  const response = await fetch(url, {method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  const data = await response.json();
  if (!response.ok) throw Error(data.error || '请求失败');
  return data;
}

function node(tag, text, cls = '') {
  const el = document.createElement(tag);
  el.textContent = text;
  el.className = cls;
  return el;
}

async function load() {
  $('#notice').textContent = '';
  try {
    [materials, locations] = await Promise.all([api('/materials'), api('/locations')]);
    const maps = new Set(locations.map(r => r.map_name));
    const before = $('#map').value;
    $('#map').replaceChildren(option('全部地图', ''), ...Array.from(maps, m => option(m, m)));
    if (maps.has(before)) $('#map').value = before;
    const stats = [['物料种类', materials.length], ['库位总数', locations.length],
      ['空库位', locations.filter(r => !r.material_code).length],
      ['库存总量', locations.reduce((n, r) => n + r.quantity, 0)]];
    $('#stats').replaceChildren(...stats.map(([label, value]) => {
      const el = node('div', label);
      el.append(node('strong', value));
      return el;
    }));
    render();
  } catch (error) {
    $('#notice').textContent = '加载失败，请刷新。' + error.message;
  }
}

function render() {
  const bins = tab === 'locations';
  const needle = $('#search').value.trim().toLowerCase();
  const map = $('#map').value;
  document.querySelectorAll('[data-tab]').forEach(b => b.setAttribute('aria-pressed', b.dataset.tab === tab));
  $('#search').placeholder = bins ? '搜索库位、物料编码或名称' : '搜索物料编码或名称';
  $('#map').hidden = !bins;
  $('#add').textContent = bins ? '新增库位' : '新增物料';
  const headers = bins ? ['库位号','地图','关联物料','库存','X (m)','Y (m)','朝向 (°)','高度 (mm)','操作']
    : ['物料编码','物料名称','备注','库位数','库存总量','操作'];
  const head = node('tr','');
  headers.forEach(h => head.append(node('th',h)));
  $('thead').replaceChildren(head);
  const names = new Map(materials.map(m => [m.material_code,m.name]));
  const body = $('tbody');
  body.replaceChildren();
  for (const row of bins ? locations : materials) {
    if (bins && map && map !== row.map_name) continue;
    const code = row.material_code, name = names.get(code);
    if (![row.location_code,code,name].some(v => v?.toLowerCase().includes(needle))) continue;
    const tr = body.insertRow();
    const cells = bins ? [row.location_code,row.map_name,code ? code + ' · ' + name : '空库位',
      row.quantity,row.x ?? '未标定',row.y,row.yaw,row.height]
      : [code,row.name,row.remark || '—',row.location_count,row.total_quantity];
    cells.forEach((v,i) => tr.append(node('td',v ?? '—',
      !bins && i === 2 ? 'note' : (v == null || (bins && i === 2 && !code) ? 'muted' : ''))));
    const actions = tr.insertCell();
    function action(label, handler, cls) {
      const button = node('button',label,cls);
      button.onclick = () => handler(row);
      actions.append(button);
    }
    if (bins && code) action('调库存', adjust);
    action('编辑', edit);
    action('删除', remove, 'remove');
  }
  const n = body.rows.length;
  $('#foot').textContent = '共 ' + n + ' 条记录';
  if (!n) {
    const cell = body.insertRow().insertCell();
    cell.className = 'empty';
    cell.colSpan = headers.length;
    cell.textContent = needle || (bins && map) ? '没有符合条件的记录' : bins ? '暂无库位，请新增库位' : '暂无物料，请先新增物料';
  }
}

function openForm(title, markup, handler, label = '保存', danger = false) {
  $('#title').textContent = title;
  $('#error').textContent = '';
  $('#fields').innerHTML = markup;
  save.textContent = label;
  save.className = danger ? 'danger' : 'primary';
  submit = handler;
  dialog.showModal();
}

form.onsubmit = async event => {
  event.preventDefault();
  if (busy) return;
  busy = save.disabled = true;
  $('#error').textContent = '';
  try {
    if (await submit() !== false) {
      dialog.close();
      await load();
    }
  } catch (err) {
    $('#error').textContent = err.message;
  } finally {
    busy = save.disabled = false;
  }
};
$('#cancel').onclick = $('#close').onclick = () => { if (!busy) dialog.close(); };
dialog.oncancel = event => { if (busy) event.preventDefault(); };
dialog.onclose = () => { submit = null; $('#fields').replaceChildren(); };
const field = key => form.elements.namedItem(key);
function number(key) {
  const input = field(key);
  if (!input.value) return null;
  const value = Number(input.value);
  if (input.step === '1' && !Number.isSafeInteger(value)) throw Error('数量超出页面支持的安全整数范围');
  return value;
}

function edit(row) {
  const bins = tab === 'locations';
  const id = bins ? 'location_code' : 'material_code';
  const markup = bins ? `
    <label class="half">库位号<input required name="location_code"></label>
    <label class="half">地图名<input required name="map_name"></label>
    <label class="half">关联物料<select name="material_code"></select></label>
    <label class="half">库存数量<input required type="number" min="0" step="1" name="quantity"></label>
    <p class="muted">底盘导航位姿可全部留空。更换物料需填写新数量，解除关联会清零。</p>
    <label class="third">X (m)<input type="number" step="any" name="x"></label>
    <label class="third">Y (m)<input type="number" step="any" name="y"></label>
    <label class="third">朝向 (°)<input type="number" step="any" name="yaw"></label>
    <label>库位高度 (mm)<input type="number" step="any" min="0" name="height"></label>`
  : `<label>物料编码<input name="material_code" required></label>
    <label>物料名称<input name="name" required></label>
    <label>备注<textarea name="remark" rows="4"></textarea></label>`;
  openForm((row ? '编辑' : '新增') + (bins ? '库位' : '物料'), markup, async () => {
    const data = Object.fromEntries(new FormData(form));
    if (bins) {
      data.material_code = data.material_code || null;
      for (const k of ['x','y','yaw','height','quantity']) data[k] = number(k);
      if (row && data.material_code === row.material_code && data.quantity === row.quantity) delete data.quantity;
    }
    if (row) {
      for (const key of Object.keys(data)) {
        if (key !== 'quantity' && row[key] === data[key]) delete data[key];
      }
    }
    await api(row ? path(tab,row[id]) : '/' + tab,row ? 'PATCH' : 'POST',data);
    $('#search').value = '';
    if (bins) $('#map').value = '';
  });
  if (bins) {
    const select = field('material_code');
    select.add(option('空库位',''));
    materials.forEach(m => select.add(option(m.material_code + ' · ' + m.name,m.material_code)));
    field('map_name').value = $('#map').value || locations[0]?.map_name || '';
    select.onchange = () => {
      field('quantity').disabled = !select.value;
      field('quantity').value = select.value ? (select.value === row?.material_code ? row.quantity : '') : 0;
    };
  }
  if (row) {
    for (const el of form.elements) if (el.name) el.value = row[el.name] ?? '';
    field(id).disabled = true;
  }
  if (bins) field('material_code').onchange();
}

function adjust(row) {
  openForm('调整库存 · ' + row.location_code, `
    <p id="current"></p>
    <label>操作<select name="mode"><option value="plus">增加</option><option value="minus">扣减</option><option value="set">设置为</option></select></label>
    <label>数量<input name="amount" type="number" required min="1" step="1"></label>`, () => {
    const mode = field('mode').value, amount = number('amount');
    const url = path('locations',row.location_code);
    return mode === 'set' ? api(url + '/quantity','PUT',{quantity:amount})
      : api(url + '/adjust','POST',{delta:mode === 'minus' ? -amount : amount});
  });
  $('#current').textContent = row.material_code + ' · 当前库存 ' + row.quantity + ' 件';
  field('mode').onchange = () => {field('amount').min = field('mode').value === 'set' ? 0 : 1;};
}

function remove(row) {
  const bins = tab === 'locations';
  const code = bins ? row.location_code : row.material_code;
  openForm('确认删除 ' + code + '？','<p id="impact"></p>', () => api(path(tab,code),'DELETE'),'确认删除',true);
  $('#impact').textContent = bins ? '该库位及其 ' + row.quantity + ' 件库存将被删除，物料目录保留。'
    : '将解除 ' + row.location_count + ' 个库位的关联并清零 ' + row.total_quantity + ' 件库存。库位和标定信息保留。';
}

function reset() {
  let csv, preview;
  openForm('CSV 全量重置',`
    <p>文件将替换所有地图下的物料和库位。请先预览，确认后无法撤销。</p>
    <a href="/template.csv" download>下载 DEMO 空库位模板</a>
    <label>选择 UTF-8 CSV 文件<input name="file" type="file" accept=".csv" required></label>
    <strong id="preview"></strong>`, async () => {
    if (!preview) {
      const input = field('file');
      if (input.files[0].size > 8388608) throw Error('文件过大');
      const file = input.files[0];
      const text = new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
      const result = await api('/reset/preview','POST',{csv:text});
      if (input.files[0] !== file) return false;
      csv = text;
      preview = result;
      $('#preview').textContent = '替换后：' + preview.materials + ' 种物料，' + preview.locations + ' 个库位，' + preview.quantity + ' 件库存。';
      save.textContent = '确认清空并替换';
      save.className = 'danger';
      return false;
    }
    await api('/reset','POST',{csv,digest:preview.digest,confirm:true});
    $('#map').value = $('#search').value = '';
  }, '校验并预览');
  field('file').onchange = () => {
    csv = preview = null;
    $('#error').textContent = $('#preview').textContent = '';
    save.textContent = '校验并预览';
    save.className = 'primary';
  };
}

document.querySelectorAll('[data-tab]').forEach(button => button.onclick = () => {
  tab = button.dataset.tab;
  $('#search').value = '';
  render();
});
$('#refresh').onclick = load;
$('#search').oninput = $('#map').onchange = render;
$('#add').onclick = () => edit();
$('#reset').onclick = reset;
load();
