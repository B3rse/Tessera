const el = (id) => document.getElementById(id);
let slide = new URLSearchParams(location.search).get('slide');
let atlas;
let pinsChanged = false;
const v = OpenSeadragon({
  id: 'view',
  drawer: 'canvas',
  showNavigationControl: false,
  showNavigator: true,
  navigatorPosition: 'BOTTOM_RIGHT',
  animationTime: 0.45,
  maxZoomPixelRatio: 3,
  imageLoaderLimit: 6,
});
let item,
  notes = [],
  adding = false,
  ready = false;
v.addHandler(
  'open-failed',
  () => (el('status').textContent = 'Cannot open slide'),
);
v.addHandler('open', async () => {
  item = v.world.getItemAt(0);
  const size = item.getContentSize();
  el('status').textContent = size.x + ' × ' + size.y + ' px';
  try {
    const res = await fetch('slides/' + slide + '.json', { cache: 'no-store' });
    if (res.status !== 404) notes = await res.json();
    if (!Array.isArray(notes)) {
      if (typeof notes.atlas === 'string' && /^[a-z+]+$/.test(notes.atlas)) {
        atlas = notes.atlas;
        el('source').href =
          'https://www.proteinatlas.org/learn/dictionary/normal/' + atlas;
        el('credit').hidden = false;
        el('status').textContent += ' · Reduced resolution';
      }
      strokes = notes.strokes;
      notes = notes.pins;
    }
    paint();
    render();
  } catch {
    el('hint').textContent = 'Could not read notes file.';
  }
  el('pdf').disabled = false;
  ready = true;
  onSlideReady();
});
function render() {
  v.clearOverlays();
  el('list').replaceChildren();
  notes.forEach(({ x, y, text }, i) => {
    const point = item.imageToViewportCoordinates(x, y);
    const row = document.createElement('button');
    row.textContent = i + 1 + '. ' + text;
    row.onclick = () => {
      v.viewport.zoomTo(
        Math.max(v.viewport.getHomeZoom() * 4, item.imageToViewportZoom(0.8)),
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
  adding = !adding;
  el('add').textContent = adding ? 'Cancel' : 'Add pin';
  el('hint').textContent = adding
    ? 'Click a location on the slide.'
    : 'Export before reloading to keep edits.';
};
v.addHandler('canvas-click', (e) => {
  if (!adding || !item || !e.quick) return;
  e.preventDefaultAction = true;
  const p = item.viewportToImageCoordinates(
    v.viewport.pointFromPixel(e.position, true),
  );
  const size = item.getContentSize();
  if (p.x < 0 || p.y < 0 || p.x >= size.x || p.y >= size.y) return;
  const text = prompt('Teaching note')?.trim();
  el('add').click();
  if (text) {
    pinsChanged = true;
    notes.push({ x: Math.floor(p.x), y: Math.floor(p.y), text });
    el('show').checked = true;
    render();
  }
});
el('save').onclick = () => {
  const a = document.createElement('a');
  a.download = slide + '.json';
  a.href = URL.createObjectURL(
    new Blob([JSON.stringify({ pins: notes, strokes, atlas })], {
      type: 'application/json',
    }),
  );
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
