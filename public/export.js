let exporting = false;

// Composite at the viewer's backing resolution, without navigator or controls.
function capture(viewer, view, limit = Infinity) {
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
      c.fillStyle = '#006961';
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

async function savedImage(entry, view) {
  if (entry) {
    const blob = await entry.image;
    if (blob) {
      try {
        return { canvas: await createImageBitmap(blob), labels: entry.labels };
      } catch {
        // Fall back to the original tiles when browser decoding fails.
      }
    }
  }
  return renderSaved(view);
}

// Render saved bounds independently so a live class never sees export navigation.
async function renderSaved(view) {
  const host = document.createElement('div');
  const scale = 1500 / Math.max(view.width, view.height);
  Object.assign(host.style, {
    position: 'fixed',
    left: '-3000px',
    top: '0',
    width: Math.max(1, Math.round(view.width * scale)) + 'px',
    height: Math.max(1, Math.round(view.height * scale)) + 'px',
  });
  document.body.append(host);
  const viewer = OpenSeadragon({
    element: host,
    drawer: 'canvas',
    showNavigationControl: false,
    mouseNavEnabled: false,
    blendTime: 0,
    animationTime: 0,
    maxZoomPixelRatio: 1000,
    minZoomLevel: 0.0001,
    imageLoaderLimit: 6,
  });
  let timer;
  try {
    await new Promise((resolve, reject) => {
      timer = setTimeout(() => reject(Error('Slide loading timed out')), 30000);
      viewer.addHandler('open-failed', () =>
        reject(Error('Cannot open slide')),
      );
      viewer.addHandler('open', () => {
        viewer.viewport.fitBounds(
          new OpenSeadragon.Rect(view.x, view.y, view.width, view.height),
          true,
        );
        viewer.addHandler('update-viewport', () => {
          if (viewer.world.getItemAt(0)?.getFullyLoaded()) resolve();
        });
        viewer.forceRedraw();
      });
      viewer.open('slides/' + view.slide + '.dzi');
    });
    return capture(viewer, view);
  } finally {
    clearTimeout(timer);
    viewer.destroy();
    host.remove();
  }
}

function wrapText(ctx, text) {
  const lines = [];
  for (const paragraph of text.split('\n')) {
    let line = '';
    for (const word of paragraph.split(/(\s+)/)) {
      if (line && ctx.measureText(line + word).width > 520) {
        lines.push(line);
        line = '';
      }
      if (ctx.measureText(word).width <= 520) line += word;
      else
        for (const ch of word) {
          if (ctx.measureText(line + ch).width > 520) {
            lines.push(line);
            line = '';
          }
          line += ch;
        }
    }
    lines.push(line);
  }
  return lines;
}

// Keep one page per slide. Extend the page for long notes instead of clipping.
async function addPage(pdf, draft, { canvas, labels }, total) {
  const sheet = document.createElement('canvas');
  const c = sheet.getContext('2d');
  const body = '12px system-ui';
  c.font = body;
  const lines = [];
  for (const [heading, entries] of [
    ['Visible pins', labels],
    ['My comments', draft.comment.trim() ? [draft.comment.trim()] : []],
  ]) {
    if (!entries.length) continue;
    lines.push({ text: heading, heading: true });
    for (const entry of entries) {
      for (const text of wrapText(c, entry)) lines.push({ text });
    }
  }
  const top = draft.source ? 108 : 85;
  const ratio = Math.min(523 / canvas.width, 480 / canvas.height);
  const width = canvas.width * ratio,
    height = canvas.height * ratio;
  const pageHeight = Math.max(
    842,
    Math.ceil(top + height + 80 + lines.length * 18 + 24),
  );
  if (pageHeight > 14400)
    throw Error('Too much text for one page. Shorten the comments or pins.');
  const page = pdf.addPage([595, pageHeight]);
  // Use bounded canvas strips even for a long page.
  const stripHeight = 842;
  for (let offset = 0; offset < pageHeight; offset += stripHeight) {
    const size = Math.min(stripHeight, pageHeight - offset);
    sheet.width = 1785;
    sheet.height = 3 * size;
    c.scale(3, 3);
    c.fillStyle = 'white';
    c.fillRect(0, 0, 595, size);
    c.translate(0, -offset);
    c.fillStyle = '#006961';
    c.font = 'bold 11px system-ui';
    c.fillText(
      'TESSERA     /     ' + pdf.getPageCount() + ' of ' + total,
      36,
      36,
    );
    c.font = 'bold 17px system-ui';
    c.fillStyle = '#193e42';
    c.fillText(
      draft.title + (draft.teacherView ? ' · Teacher view' : ''),
      36,
      64,
      523,
    );
    if (draft.source) {
      c.font = '9px system-ui';
      c.fillText(
        'Human Protein Atlas · Reduced resolution · CC BY 4.0 · https://creativecommons.org/licenses/by/4.0/',
        36,
        80,
        523,
      );
      c.fillText(draft.source, 36, 94, 523);
    }
    c.drawImage(canvas, (595 - width) / 2, top, width, height);
    let y = top + height + 9;
    for (const { text, heading } of lines) {
      y += heading ? 30 : 18;
      c.font = heading ? 'bold 13px system-ui' : body;
      c.fillStyle = heading ? '#006961' : '#193e42';
      c.fillText(text, 36, y);
    }
    const image = await pdf.embedJpg(sheet.toDataURL('image/jpeg', 0.94));
    page.drawImage(image, {
      x: 0,
      y: pageHeight - offset - size,
      width: 595,
      height: size,
    });
  }
}

async function download(set) {
  if (exporting || !ready) return;
  exporting = true;
  const status = el('result');
  try {
    el('pdf').disabled = true;
    el('allPdf').disabled = true;
    el('clearSet').disabled = true;
    const entries = set
      ? [...savedSlides].map((id) => {
          const stored = drafts.get(id);
          return id === slide && !personal && !stored?.frozen
            ? draftState()
            : stored;
        })
      : [draftState()];
    const pages = structuredClone(
      entries.map(({ history, ...entry }) => entry),
    );
    const filename = set ? 'Tessera-session.pdf' : slide + '.pdf';
    const images = entries.map((entry) => snapshots.get(entry));
    const active = pages.findIndex(
      (page) => page.view.slide === slide && !page.frozen && !personal,
    );
    const current =
      !set || (active >= 0 && item.getFullyLoaded())
        ? capture(v, pages[set ? active : 0].view, set ? 1600 : Infinity)
        : null;
    const pdf = await PDFLib.PDFDocument.create();
    for (const [index, draft] of pages.entries()) {
      status.textContent =
        'Preparing ' +
        (index + 1) +
        ' of ' +
        pages.length +
        ' · ' +
        draft.title;
      const image =
        current && (!set || index === active)
          ? current
          : await savedImage(images[index], draft.view);
      try {
        await addPage(pdf, draft, image, pages.length);
      } finally {
        image.canvas.close?.();
      }
    }
    const a = document.createElement('a');
    a.href = URL.createObjectURL(
      new Blob([await pdf.save()], { type: 'application/pdf' }),
    );
    a.download = filename;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    status.textContent =
      'PDF prepared locally · ' +
      pages.length +
      (pages.length === 1 ? ' page' : ' pages');
  } catch (error) {
    console.error(error);
    status.textContent = 'Could not export. ' + error.message;
  } finally {
    exporting = false;
    el('pdf').disabled = !ready;
    renderDeck();
  }
}
el('pdf').onclick = () => download(false);
el('allPdf').onclick = () => download(true);
