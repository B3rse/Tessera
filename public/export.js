import { deck, active, el, session, v, config } from './state.js';
import { draftState, snapshots, renderDeck } from './deck.js';

import { capture } from './capture.js';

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
  const scale = config.snapshotPixels / Math.max(view.width, view.height);
  Object.assign(host.style, {
    position: 'fixed',
    right: '100%',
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
    imageLoaderLimit: config.imageLoaderLimit,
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
    return capture(viewer, view, config.snapshotPixels);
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

function attribution({ name, change, license }) {
  return [name, change, license?.name, license?.url]
    .filter(Boolean)
    .join(' · ');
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
  const top = draft.credit ? 108 : 85;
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
    c.fillStyle = '#9b0014';
    c.font = 'bold 11px system-ui';
    c.fillText(
      'TESSERA     /     ' + pdf.getPageCount() + ' of ' + total,
      36,
      36,
    );
    c.font = 'bold 17px system-ui';
    c.fillStyle = '#302629';
    c.fillText(
      draft.title + (draft.teacherView ? ' · Teacher view' : ''),
      36,
      64,
      523,
    );
    if (draft.credit) {
      c.font = '9px system-ui';
      c.fillText(attribution(draft.credit), 36, 80, 523);
      c.fillText(draft.credit.url, 36, 94, 523);
    }
    c.drawImage(canvas, (595 - width) / 2, top, width, height);
    let y = top + height + 9;
    for (const { text, heading } of lines) {
      y += heading ? 30 : 18;
      c.font = heading ? 'bold 13px system-ui' : body;
      c.fillStyle = heading ? '#9b0014' : '#302629';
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

function downloadName(base, extension) {
  const input = prompt('File name (' + extension + ')', base);
  if (input === null) return null;
  let name = input.trim().replace(/[\\/:*?"<>|]/g, '_');
  if (name.toLowerCase().endsWith(extension)) {
    name = name.slice(0, -extension.length).trimEnd();
  }
  return (name || base) + extension;
}

function downloadFile(filename, data, type) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([data], { type }));
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}

el('save').onclick = () => {
  const filename = downloadName(active.slide, '.json');
  if (!filename) return;
  const data = JSON.stringify({
    pins: active.notes,
    strokes: active.strokes,
    credit: active.credit,
  });
  downloadFile(filename, data, 'application/json');
};

async function download(set) {
  if (deck.exporting || !active.ready) return;
  const filename = downloadName(set ? 'Tessera-session' : active.slide, '.pdf');
  if (!filename) return;
  deck.exporting = true;
  const status = el('result');
  try {
    el('pdf').disabled = true;
    el('allPdf').disabled = true;
    el('clearSet').disabled = true;
    const entries = set
      ? [...deck.savedSlides].map((id) => {
          const stored = deck.drafts.get(id);
          return id === active.slide && !session.personal && !stored?.frozen
            ? draftState()
            : stored;
        })
      : [draftState()];
    const pages = structuredClone(
      entries.map(({ history, ...entry }) => entry),
    );
    const images = entries.map((entry) => snapshots.get(entry));
    const activeIndex = pages.findIndex(
      (page) =>
        page.view.slide === active.slide && !page.frozen && !session.personal,
    );
    const current =
      !set || (activeIndex >= 0 && active.item.getFullyLoaded())
        ? capture(
            v,
            pages[set ? activeIndex : 0].view,
            set ? config.snapshotPixels : Infinity,
          )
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
        current && (!set || index === activeIndex)
          ? current
          : await savedImage(images[index], draft.view);
      try {
        await addPage(pdf, draft, image, pages.length);
      } finally {
        image.canvas.close?.();
      }
    }
    downloadFile(filename, await pdf.save(), 'application/pdf');
    status.textContent =
      'PDF prepared locally · ' +
      pages.length +
      (pages.length === 1 ? ' page' : ' pages');
  } catch (error) {
    console.error(error);
    status.textContent = 'Could not export. ' + error.message;
  } finally {
    deck.exporting = false;
    el('pdf').disabled = !active.ready;
    renderDeck();
  }
}
el('pdf').onclick = () => download(false);
el('allPdf').onclick = () => download(true);
