import { el, deck, active, session, config, v } from './state.js';
import { slideTitle, choose } from './library.js';
import { snapshot, showView } from './viewer.js';
import { historyStack, setTool, lines } from './drawing.js';
import { capture } from './capture.js';

window.addEventListener('beforeunload', (event) => {
  if (
    session.presenter ||
    deck.savedSlides.size ||
    el('comment').value ||
    active.pinsChanged ||
    historyStack.length
  ) {
    event.preventDefault();
    event.returnValue = true;
  }
});

function renderDeck() {
  const list = el('savedSlides');
  const ids = [...deck.savedSlides];
  const index = ids.indexOf(active.slide);
  const frozen = deck.drafts.get(active.slide)?.frozen;
  const locked = !active.ready || !!session.personal;
  el('setCount').textContent = ids.length;
  el('setNav').hidden = !ids.length;
  el('saveSlide').disabled = !active.ready;
  el('saveSlide').textContent = index < 0 ? 'Save slide' : 'Update slide';
  el('allPdf').disabled = !active.ready || !ids.length || deck.exporting;
  el('clearSet').disabled = !deck.savedSlides.size || deck.exporting;
  el('deckHint').textContent = session.presenter
    ? 'Temporary until you stop presenting or reload.'
    : session.personal
      ? 'Save a private copy of the teacher view. Explore independently to review it.'
      : 'Private to this tab until you clear the set or reload.';
  if (!ids.length) {
    list.replaceChildren();
    return;
  }
  const placeholder = new Option('Go to saved slide', '');
  placeholder.disabled = true;
  list.replaceChildren(placeholder);
  for (const [i, id] of ids.entries()) {
    const option = new Option(i + 1 + '. ' + slideTitle(id), id);
    option.title = id;
    list.add(option);
  }
  list.value = index < 0 || frozen ? '' : active.slide;
  list.disabled = locked;
  list.title = list.selectedOptions[0]?.text || '';
  el('prevSaved').disabled = locked || index === 0;
  el('nextSaved').disabled = locked || index === ids.length - 1;
  el('prevSaved').onclick = () => openSaved(ids.at(index < 0 ? -1 : index - 1));
  el('nextSaved').onclick = () => openSaved(ids[index + 1]);
}

function openSaved(id) {
  if (id === active.slide) {
    const saved = deck.drafts.get(id);
    if (
      saved?.frozen &&
      confirm('Open the saved teacher view instead of your current view?')
    ) {
      saved.frozen = false;
      restoreDraft(saved, id);
    }
    renderDeck();
    return;
  }
  choose(id);
}
el('savedSlides').onchange = (event) => openSaved(event.target.value);

el('saveSlide').onclick = () => {
  if (
    deck.savedSlides.has(active.slide) &&
    (session.personal || deck.drafts.get(active.slide)?.frozen) &&
    !confirm('Replace the saved view of this slide?')
  )
    return;
  deck.savedSlides.add(active.slide);
  const draft = draftState();
  if (session.personal) {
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
  if (session.personal && deck.drafts.get(active.slide)?.frozen)
    deck.drafts.get(active.slide).comment = el('comment').value;
});

function draftState() {
  return {
    view: snapshot(),
    title: el('title').textContent,
    source: active.atlas ? el('source').href : '',
    teacherView: !!session.personal,
    comment: el('comment').value,
    history: historyStack.slice(),
    pinsChanged: active.pinsChanged,
  };
}

v.addHandler('slide-selected', ({ id }) => {
  if (active.ready) {
    if (active.pinsChanged || historyStack.length || el('comment').value)
      deck.savedSlides.add(active.slide);
    if (
      !deck.drafts.get(active.slide)?.frozen &&
      (session.presenter || deck.savedSlides.has(active.slide))
    )
      storeDraft(draftState());
  }
  const draft = deck.drafts.get(id);
  if (draft) draft.frozen = false;
  restoreDraft(draft, id);
});

function restoreDraft(draft, id) {
  setTool('pan');
  historyStack.length = 0;
  if (draft) historyStack.push(...draft.history);
  active.pinsChanged = draft?.pinsChanged || false;
  el('comment').value = draft?.comment || '';
  el('show').checked = el('visible').checked = true;
  lines.style.display = '';
  showView(draft ? structuredClone(draft.view) : { slide: id });
}

// Cache only the exported field, never an entire pyramid. The keys are
// individual draft objects so a presenter and a private set can share a tab.
const snapshots = new Map();

function storeDraft(draft) {
  const previous = deck.drafts.get(active.slide);
  // A fast skip through a saved view can happen before its tiles reload.
  // Keep the existing snapshot if the displayed field and marks are unchanged.
  if (snapshots.has(previous) && !active.item?.getFullyLoaded()) {
    const a = previous.view;
    const b = draft.view;
    const sameBounds = ['x', 'y', 'width', 'height'].every(
      (key) => Math.abs(a[key] - b[key]) < 1e-10,
    );
    if (
      sameBounds &&
      a.pins === b.pins &&
      a.ink === b.ink &&
      JSON.stringify(a.notes) === JSON.stringify(b.notes) &&
      JSON.stringify(a.strokes) === JSON.stringify(b.strokes)
    ) {
      Object.assign(previous, draft);
      return;
    }
  }
  snapshots.delete(previous);
  deck.drafts.set(active.slide, draft);
  if (!deck.savedSlides.has(active.slide) || !active.item?.getFullyLoaded())
    return;
  const { canvas, labels } = capture(v, draft.view, config.snapshotPixels);
  const entry = { labels, size: 0 };
  snapshots.set(draft, entry);
  entry.image = new Promise((resolve) =>
    canvas.toBlob(resolve, 'image/jpeg', 0.92),
  );
  entry.image.then((blob) => {
    // Compression can finish after a draft has been cleared or replaced.
    if (!snapshots.has(draft)) return;
    if (!blob) {
      snapshots.delete(draft);
      return;
    }
    entry.size = blob.size;
    let total = 0;
    for (const image of snapshots.values()) total += image.size;
    for (const [old, image] of snapshots) {
      if (total <= config.snapshotMiB * 1024 * 1024) break;
      total -= image.size;
      snapshots.delete(old);
    }
  });
}

function clearDrafts() {
  for (const draft of deck.drafts.values()) snapshots.delete(draft);
  deck.drafts.clear();
  deck.savedSlides.clear();
}

export {
  renderDeck,
  clearDrafts,
  restoreDraft,
  draftState,
  storeDraft,
  snapshots,
};
