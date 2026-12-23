// Per-tab slide drafts and bounded snapshots shared by the viewer and PDF export.
let drafts = new Map();
let savedSlides = new Set();

function renderDeck() {
  const list = el('savedSlides');
  list.replaceChildren();
  const saved = savedSlides.has(slide);
  el('saveSlide').disabled = !ready;
  el('saveSlide').textContent = saved
    ? 'Update saved slide'
    : 'Save current slide';
  el('allPdf').disabled = !ready || !savedSlides.size || exporting;
  el('allPdf').textContent = 'Download set PDF (' + savedSlides.size + ')';
  el('clearSet').disabled = !savedSlides.size || exporting;
  el('deckHint').textContent = presenter
    ? 'Temporary until you stop presenting or reload.'
    : personal
      ? 'Save a private copy of the teacher view. Explore independently to review it.'
      : 'Private to this tab until you clear the set or reload.';
  for (const id of savedSlides) {
    const button = document.createElement('button');
    button.textContent = catalogue.find((row) => row.id === id)?.title || id;
    button.disabled =
      !ready || !!personal || (slide === id && !drafts.get(id)?.frozen);
    button.setAttribute('aria-current', id === slide);
    button.onclick = () => {
      if (id === slide) {
        const saved = drafts.get(id);
        if (
          !confirm('Open the saved teacher view instead of your current view?')
        )
          return;
        saved.frozen = false;
        restoreDraft(saved, id);
        renderDeck();
        return;
      }
      if (!matches.some((row) => row.id === id)) el('reset').click();
      choose({ id });
    };
    list.append(button);
  }
}
el('saveSlide').onclick = () => {
  if (
    savedSlides.has(slide) &&
    (personal || drafts.get(slide)?.frozen) &&
    !confirm('Replace the saved view of this slide?')
  )
    return;
  savedSlides.add(slide);
  const draft = draftState();
  if (personal) {
    draft.frozen = true;
    draft.history = [];
    draft.pinsChanged = false;
  }
  storeDraft(structuredClone(draft));
  renderDeck();
};
el('clearSet').onclick = () => {
  if (!confirm('Clear saved slides? The current view will stay open.')) return;
  clearDrafts();
  renderDeck();
};
el('comment').addEventListener('input', () => {
  if (personal && drafts.get(slide)?.frozen)
    drafts.get(slide).comment = el('comment').value;
});

function draftState() {
  return {
    view: snapshot(),
    title: el('title').textContent,
    source: atlas ? el('source').href : '',
    teacherView: !!personal,
    comment: el('comment').value,
    history: historyStack.slice(),
    pinsChanged,
  };
}

function changeSlide(id) {
  if (pinsChanged || historyStack.length || el('comment').value)
    savedSlides.add(slide);
  if (!drafts.get(slide)?.frozen && (presenter || savedSlides.has(slide))) {
    storeDraft(draftState());
  }
  const draft = drafts.get(id);
  if (draft) draft.frozen = false;
  restoreDraft(draft, id);
}

function restoreDraft(draft, id) {
  if (adding) el('add').click();
  setTool('pan');
  historyStack.length = 0;
  if (draft) historyStack.push(...draft.history);
  pinsChanged = draft?.pinsChanged || false;
  el('comment').value = draft?.comment || '';
  el('show').checked = el('visible').checked = true;
  lines.style.display = '';
  showView(draft?.view || { slide: id });
}

// Cache only the exported field, never an entire pyramid. The keys are
// individual draft objects so a presenter and a private set can share a tab.
const snapshotLimit = 32 * 1024 * 1024;
const snapshots = new Map();

function storeDraft(draft) {
  snapshots.delete(drafts.get(slide));
  drafts.set(slide, draft);
  if (!savedSlides.has(slide) || !item?.getFullyLoaded()) return;
  const { canvas, labels } = capture(v, draft.view, 1600);
  const entry = { labels, size: 0 };
  snapshots.set(draft, entry);
  entry.image = new Promise((resolve) => {
    canvas.toBlob(
      (blob) => {
        // The draft may have been cleared or replaced during compression.
        if (snapshots.has(draft)) {
          if (!blob) snapshots.delete(draft);
          else {
            entry.size = blob.size;
            let total = 0;
            for (const image of snapshots.values()) total += image.size;
            for (const [old, image] of snapshots) {
              if (total <= snapshotLimit) break;
              total -= image.size;
              snapshots.delete(old);
            }
          }
        }
        resolve(blob);
      },
      'image/jpeg',
      0.92,
    );
  });
}

function clearDrafts() {
  for (const draft of drafts.values()) snapshots.delete(draft);
  drafts.clear();
  savedSlides.clear();
}
