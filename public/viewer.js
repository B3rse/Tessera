import { v, el, active } from './state.js';
import { paint, setTool, lines } from './drawing.js';
import { slideTitle, updateNavigation } from './library.js';

v.addHandler('open-failed', () => {
  active.pending = null;
  el('status').textContent =
    'Cannot open slide. Choose another slide or retry.';
  v.raiseEvent('slide-failed');
});
v.addHandler('open', async () => {
  active.item = v.world.getItemAt(0);
  const size = active.item.getContentSize();
  el('status').textContent = size.x + ' × ' + size.y + ' px';
  try {
    const res = await fetch('slides/' + active.slide + '.json', {
      cache: 'no-store',
    });
    if (res.status !== 404) active.notes = await res.json();
    if (!Array.isArray(active.notes)) {
      if (
        typeof active.notes.atlas === 'string' &&
        /^[a-z+]+$/.test(active.notes.atlas)
      ) {
        active.atlas = active.notes.atlas;
        el('source').href =
          'https://www.proteinatlas.org/learn/dictionary/normal/' +
          active.atlas;
        el('credit').hidden = false;
        el('status').textContent += ' · Reduced resolution';
      }
      active.strokes = active.notes.strokes;
      active.notes = active.notes.pins;
    }
    paint();
    render();
  } catch {
    el('hint').textContent = 'Could not read notes file.';
  }
  el('pdf').disabled = false;
  if (active.pending?.width) display(active.pending);
  active.pending = null;
  v.raiseEvent('slide-ready');
});
function render() {
  v.clearOverlays();
  el('list').replaceChildren();
  active.notes.forEach(({ x, y, text }, i) => {
    const point = active.item.imageToViewportCoordinates(x, y);
    const row = document.createElement('button');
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
        .querySelectorAll('button')
        .forEach((b) => b.classList.toggle('active', b === row));
      row.scrollIntoView({ block: 'nearest' });
    };
    el('list').append(row);
    if (el('show').checked) {
      const pin = document.createElement('button');
      pin.className = 'pin';
      pin.textContent = i + 1;
      pin.title = text;
      pin.onpointerdown = (e) => e.stopPropagation();
      pin.onclick = () => row.click();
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
el('add').onclick = () => {
  setTool('pan');
  active.adding = !active.adding;
  el('add').textContent = active.adding ? 'Cancel' : 'Add pin';
  el('hint').textContent = active.adding
    ? 'Click a location on the slide.'
    : 'Export before reloading to keep edits.';
};
v.addHandler('canvas-click', (e) => {
  if (!active.adding || !active.item || !e.quick) return;
  e.preventDefaultAction = true;
  const p = active.item.viewportToImageCoordinates(
    v.viewport.pointFromPixel(e.position, true),
  );
  const size = active.item.getContentSize();
  if (p.x < 0 || p.y < 0 || p.x >= size.x || p.y >= size.y) return;
  const text = prompt('Teaching note')?.trim();
  el('add').click();
  if (text) {
    active.pinsChanged = true;
    active.notes.push({ x: Math.floor(p.x), y: Math.floor(p.y), text });
    el('show').checked = true;
    render();
  }
});
el('save').onclick = () => {
  const a = document.createElement('a');
  a.download = active.slide + '.json';
  a.href = URL.createObjectURL(
    new Blob(
      [
        JSON.stringify({
          pins: active.notes,
          strokes: active.strokes,
          atlas: active.atlas,
        }),
      ],
      {
        type: 'application/json',
      },
    ),
  );
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};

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
  if (view.slide === active.slide && active.ready) return display(view);
  active.item = null;
  active.pending = view;
  v.raiseEvent('slide-changing', { slide: view.slide });
  el('pdf').disabled = true;
  el('credit').hidden = true;
  active.atlas = undefined;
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
