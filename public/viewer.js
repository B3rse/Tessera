import { v, el, active } from './state.js';
import { tool, paint, setTool, lines } from './drawing.js';
import { slideTitle, updateNavigation } from './library.js';

function creditLink(link) {
  if (
    typeof link?.name !== 'string' ||
    !link.name.trim() ||
    typeof link.url !== 'string' ||
    !URL.canParse(link.url)
  )
    return null;
  const url = new URL(link.url);
  if (url.protocol !== 'https:' || url.username || url.password) return null;
  return { name: link.name, url: link.url };
}

async function loadNotes(slide) {
  const res = await fetch('slides/' + slide + '.json', { cache: 'no-store' });
  if (res.status === 404) return { pins: [], strokes: [], credit: null };
  if (!res.ok) throw Error('Cannot load notes');
  const file = await res.json();
  if (!file || typeof file !== 'object' || Array.isArray(file))
    throw Error('Expected a notes object');
  const credit = creditLink(file.credit);
  if (credit) {
    if (typeof file.credit.change === 'string')
      credit.change = file.credit.change;
    const license = creditLink(file.credit.license);
    if (license) credit.license = license;
  }
  return {
    pins: Array.isArray(file.pins) ? file.pins : [],
    strokes: Array.isArray(file.strokes) ? file.strokes : [],
    credit,
  };
}

v.addHandler('open-failed', () => {
  active.pending = null;
  el('status').textContent =
    'Cannot open slide. Choose another slide or retry.';
  v.raiseEvent('slide-failed');
});
v.addHandler('open', async () => {
  const item = v.world.getItemAt(0);
  active.item = item;
  const size = item.getContentSize();
  el('status').textContent = size.x + ' × ' + size.y + ' px';
  try {
    const { pins, strokes, credit } = await loadNotes(active.slide);
    // Ignore a response if another slide opened while we waited.
    if (item !== active.item) return;
    active.notes = pins;
    active.strokes = strokes;
    active.credit = credit;
    if (credit) {
      el('source').href = credit.url;
      el('source').textContent = credit.name;
      el('source').title = credit.change ?? '';
      el('license').hidden = !credit.license;
      if (credit.license) {
        el('licenseLink').href = credit.license.url;
        el('licenseLink').textContent = credit.license.name;
      }
      el('credit').hidden = false;
    }
    paint();
    render();
  } catch {
    if (item !== active.item) return;
    // Keep the slide usable even when annotations cannot be read or drawn.
    active.notes = [];
    active.strokes = [];
    paint();
    render();
    el('hint').textContent = 'Could not read notes file.';
  }
  el('pdf').disabled = false;
  if (active.pending?.width) display(active.pending);
  active.pending = null;
  v.raiseEvent('slide-ready');
});
function pinsChanged() {
  active.pinsChanged = true;
  render();
}

function render() {
  v.clearOverlays();
  el('list').replaceChildren();
  active.notes.forEach(({ x, y, text }, i) => {
    const point = active.item.imageToViewportCoordinates(x, y);
    const row = document.createElement('button');
    row.className = 'note';
    row.textContent = i + 1 + '. ' + text;
    row.onclick = () => {
      v.viewport.zoomTo(
        Math.max(
          v.viewport.getHomeZoom() * 4,
          active.item.imageToViewportZoom(0.8),
        ),
      );
      v.viewport.panTo(point);
      el('list')
        .querySelectorAll('.note')
        .forEach((b) => b.classList.toggle('active', b === row));
      row.scrollIntoView({ block: 'nearest' });
    };
    const remove = document.createElement('button');
    remove.className = 'removePin';
    remove.textContent = '×';
    remove.title = 'Remove pin ' + (i + 1);
    remove.setAttribute('aria-label', remove.title);
    remove.onclick = () => {
      if (!confirm('Remove pin ' + (i + 1) + ' and its note?')) return;
      active.notes.splice(i, 1);
      pinsChanged();
    };
    el('list').append(row, remove);
    if (el('show').checked) {
      const pin = document.createElement('button');
      pin.className = 'pin';
      pin.textContent = i + 1;
      pin.title = text;
      pin.onpointerdown = (e) => e.stopPropagation();
      pin.onclick = row.onclick;
      v.addOverlay({
        element: pin,
        location: point,
        placement: OpenSeadragon.Placement.CENTER,
      });
    }
  });
}
el('show').onchange = render;
el('plus').onclick = () => v.viewport.zoomBy(1.6);
el('minus').onclick = () => v.viewport.zoomBy(1 / 1.6);
el('fit').onclick = () => v.viewport.goHome();
v.addHandler('canvas-click', (e) => {
  if (tool !== 'pin' || !active.ready || !e.quick) return;
  e.preventDefaultAction = true;
  const p = active.item.viewportToImageCoordinates(
    v.viewport.pointFromPixel(e.position, true),
  );
  const size = active.item.getContentSize();
  if (p.x < 0 || p.y < 0 || p.x >= size.x || p.y >= size.y) return;
  const text = prompt('Teaching note')?.trim();
  setTool('pan');
  if (text) {
    active.notes.push({ x: Math.floor(p.x), y: Math.floor(p.y), text });
    el('show').checked = true;
    pinsChanged();
  }
});

function snapshot() {
  const { x, y, width, height } = v.viewport.getBounds(true);
  return {
    slide: active.slide,
    x,
    y,
    width,
    height,
    notes: active.notes,
    strokes: active.strokes,
    pins: el('show').checked,
    ink: el('visible').checked,
  };
}
function display(s) {
  active.notes = s.notes;
  active.strokes = s.strokes;
  el('show').checked = s.pins;
  el('visible').checked = s.ink;
  lines.style.display = s.ink ? '' : 'none';
  v.viewport.fitBounds(
    new OpenSeadragon.Rect(s.x, s.y, s.width, s.height),
    true,
  );
  paint();
  render();
}
function showView(view) {
  if (view.slide === active.slide && active.ready && view.width)
    return display(view);
  active.item = null;
  active.pending = view;
  v.raiseEvent('slide-changing', { slide: view.slide });
  el('pdf').disabled = true;
  el('credit').hidden = true;
  active.credit = null;
  el('source').removeAttribute('href');
  active.notes = [];
  active.strokes = [];
  lines.replaceChildren();
  el('list').replaceChildren();
  active.slide = view.slide;
  el('title').textContent = slideTitle(active.slide);
  el('status').textContent = 'Opening…';
  updateNavigation();
  v.open('slides/' + active.slide + '.dzi');
}

export { snapshot, showView };
