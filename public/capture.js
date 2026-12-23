// Composite at the viewer's backing resolution, without navigator or controls.
export function capture(viewer, view, limit = Infinity) {
  const source = viewer.drawer.canvas;
  const canvas = document.createElement('canvas');
  const scale = Math.min(1, limit / Math.max(source.width, source.height));
  canvas.width = Math.max(1, Math.round(source.width * scale));
  canvas.height = Math.max(1, Math.round(source.height * scale));
  const c = canvas.getContext('2d');
  c.fillStyle = '#edece9';
  c.fillRect(0, 0, canvas.width, canvas.height);
  c.drawImage(source, 0, 0, canvas.width, canvas.height);
  const w = viewer.container.clientWidth,
    h = viewer.container.clientHeight;
  c.scale(canvas.width / w, canvas.height / h);
  const project = ([x, y]) =>
    viewer.viewport.pixelFromPoint(
      viewer.world.getItemAt(0).imageToViewportCoordinates(x, y),
      true,
    );
  if (view.ink) {
    c.strokeStyle = '#0757cd';
    c.lineWidth = 3;
    c.lineJoin = c.lineCap = 'round';
    for (const path of view.strokes) {
      c.beginPath();
      for (const p of path) {
        const { x, y } = project(p);
        c.lineTo(x, y);
      }
      c.stroke();
    }
  }
  const labels = [];
  if (view.pins)
    view.notes.forEach((note, i) => {
      const { x, y } = project([note.x, note.y]);
      if (x < 0 || y < 0 || x > w || y > h) return;
      c.beginPath();
      c.arc(x, y, 15, 0, Math.PI * 2);
      c.fillStyle = '#9b0014';
      c.fill();
      c.strokeStyle = 'white';
      c.lineWidth = 2;
      c.stroke();
      c.fillStyle = 'white';
      c.textAlign = 'center';
      c.textBaseline = 'middle';
      c.font = '15px system-ui';
      c.fillText(i + 1, x, y);
      labels.push(i + 1 + '. ' + note.text);
    });
  return { canvas, labels };
}
