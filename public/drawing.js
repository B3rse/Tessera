import { el, active, v } from './state.js';

const ink = el('ink'),
  lines = el('lines');
let tool = 'pan',
  current = null;
const historyStack = [];
const defaultHint = el('hint').textContent;

// Store image pixels. Only the group transform changes during navigation.
function align() {
  if (!active.item) return;
  const origin = v.viewport.pixelFromPoint(
    active.item.imageToViewportCoordinates(0, 0),
    true,
  );
  const scale = active.item.viewportToImageZoom(v.viewport.getZoom(true));
  lines.setAttribute(
    'transform',
    `translate(${origin.x} ${origin.y}) scale(${scale})`,
  );
}
v.addHandler('animation', align);
v.addHandler('update-viewport', align);
new ResizeObserver(align).observe(ink);

function line(points) {
  const node = document.createElementNS(ink.namespaceURI, 'polyline');
  node.setAttribute('vector-effect', 'non-scaling-stroke');
  node.setAttribute('points', points.join(' '));
  lines.append(node);
  return node;
}
function paint() {
  align();
  lines.replaceChildren();
  active.strokes.forEach(line);
  el('undo').disabled = !historyStack.length;
}
function setTool(name) {
  tool = name;
  const editing = tool === 'draw' || tool === 'erase';
  if (editing) {
    el('visible').checked = true;
    lines.style.display = '';
  }
  ink.classList.toggle('edit', editing);
  el('add').textContent = tool === 'pin' ? 'Cancel' : 'Add pin';
  el('hint').textContent =
    tool === 'pin' ? 'Click a location on the slide.' : defaultHint;
  for (const id of ['pan', 'draw', 'erase'])
    el(id).setAttribute('aria-pressed', id === tool);
  el('guide').textContent = {
    pin: 'Click the slide to place a pin.',
    pan: 'Scroll to zoom · Drag to move',
    draw: 'Drag to draw. Select Pan to navigate.',
    erase: 'Click a blue stroke to remove it.',
  }[tool];
}
for (const id of ['pan', 'draw', 'erase']) el(id).onclick = () => setTool(id);
el('add').onclick = () => setTool(tool === 'pin' ? 'pan' : 'pin');
el('visible').onchange = () => {
  setTool('pan');
  lines.style.display = el('visible').checked ? '' : 'none';
};
el('undo').onclick = () => {
  if (!historyStack.length) return;
  active.strokes = historyStack.pop();
  el('visible').checked = true;
  lines.style.display = '';
  paint();
};
function position(e) {
  const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(
    lines.getScreenCTM().inverse(),
  );
  const size = active.item.getContentSize();
  if (p.x >= 0 && p.y >= 0 && p.x < size.x && p.y < size.y)
    return [Math.round(p.x), Math.round(p.y)];
}
ink.onpointerdown = (e) => {
  if (!active.item || !e.isPrimary || e.button !== 0) return;
  if (tool === 'erase') {
    const i = Array.from(lines.children).indexOf(e.target);
    if (i >= 0) {
      historyStack.push(active.strokes.slice());
      active.strokes.splice(i, 1);
      paint();
    }
    return;
  }
  const start = position(e);
  if (!start || tool !== 'draw') return;
  ink.setPointerCapture(e.pointerId);
  current = { points: [start], node: line([start]) };
};
ink.onpointermove = (e) => {
  if (!current || !e.isPrimary) return;
  const p = position(e);
  if (!p || String(p) === String(current.points.at(-1))) return;
  current.points.push(p);
  const point = ink.createSVGPoint();
  [point.x, point.y] = p;
  current.node.points.appendItem(point);
};
ink.onpointerup = (e) => {
  if (!current || !e.isPrimary) return;
  if (current.points.length > 1) {
    historyStack.push(active.strokes.slice());
    active.strokes.push(current.points);
    el('undo').disabled = false;
  } else current.node.remove();
  current = null;
};
ink.onlostpointercapture = (e) => {
  if (current && e.isPrimary) {
    current.node.remove();
    current = null;
  }
};

export { tool, paint, setTool, historyStack, lines };
