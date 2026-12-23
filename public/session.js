// Public codes identify rooms. Only the creating tab keeps the write token.
let sessionCode = '';
let presenter = null;
let personal = null;
let pendingView = null;
let busy = false,
  last = '',
  sent = 0;
const followComments = new Map();
const state = (message) => (el('state').textContent = message);

function snapshot() {
  const { x, y, width, height } = v.viewport.getBounds(true);
  return {
    slide,
    x,
    y,
    width,
    height,
    notes,
    strokes,
    pins: el('show').checked,
    ink: el('visible').checked,
  };
}
function display(s) {
  notes = s.notes;
  strokes = s.strokes;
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
function controls() {
  el('code').textContent = sessionCode;
  el('present').hidden = !!sessionCode && !presenter;
  el('present').textContent = presenter ? 'Stop presenting' : 'Present';
  el('copySession').hidden = !presenter;
  el('showQR').hidden = !presenter;
  el('deck').hidden = false;
  renderDeck();
  el('follow').hidden = !!presenter;
  el('follow').textContent = personal
    ? 'Explore independently'
    : sessionCode
      ? 'Resume following'
      : 'Join session';
  el('leave').hidden = !sessionCode || !!presenter;
  for (const id of ['stage', 'edits', 'nav', 'browse', 'previous', 'next'])
    el(id).inert = !!personal || !ready;
  v.setMouseNavEnabled(!personal);
  document.body.classList.toggle('following', !!personal);
}

function showView(view) {
  if (view.slide === slide && ready) return display(view);
  if (personal) {
    followComments.set(slide, el('comment').value);
    el('comment').value = followComments.get(view.slide) || '';
  }
  pendingView = view;
  ready = false;
  controls();
  el('pdf').disabled = true;
  el('credit').hidden = true;
  atlas = undefined;
  notes = [];
  strokes = [];
  lines.replaceChildren();
  slide = view.slide;
  el('title').textContent =
    catalogue.find((row) => row.id === slide)?.title || slide;
  el('status').textContent = 'Opening…';
  updateNavigation();
  v.open('slides/' + slide + '.dzi');
}

let initial = true;
function onSlideReady() {
  if (pendingView?.width) display(pendingView);
  pendingView = null;
  controls();
  if (!initial) return;
  initial = false;
  const code = new URLSearchParams(location.search).get('session');
  if (code) join(code);
}

function pause() {
  followComments.set(slide, el('comment').value);
  const saved = personal;
  personal = null;
  last = '';
  controls();
  if (saved) {
    el('comment').value = followComments.get(saved.slide) || '';
    showView(saved);
  }
  state('Your view restored');
}

function leave(message) {
  if (personal) pause();
  sessionCode = last = '';
  followComments.clear();
  if (presenter) {
    const { before, originalUrl, previousDrafts, previousSet } = presenter;
    presenter = null;
    el('joinCard').close();
    el('qr').removeAttribute('src');
    el('joinCode').textContent = '';
    clearDrafts();
    drafts = previousDrafts;
    savedSlides = previousSet;
    history.replaceState(null, '', originalUrl);
    restoreFilters();
    restoreDraft(before, before.view.slide);
    updateNavigation();
  }
  const url = new URL(location.href);
  url.searchParams.delete('session');
  history.replaceState(null, '', url);
  controls();
  state(message);
}

function sharedView() {
  const s = snapshot();
  if (!s.pins) s.notes = [];
  if (!s.ink) s.strokes = [];
  return JSON.stringify(s);
}

async function post(data, key, token = '') {
  const response = await fetch('live/' + (token ? sessionCode : ''), {
    method: 'POST',
    redirect: 'error',
    signal: AbortSignal.timeout(8000),
    headers: {
      'Content-Type': 'application/json',
      'X-Presenter': key,
      'X-Session-Token': token,
    },
    body: data,
  });
  if (!response.ok) throw Error(String(response.status));
  return response;
}

el('present').onclick = async () => {
  if (!ready || busy || personal) return;
  busy = true;
  try {
    if (presenter) {
      await post('null', presenter.key, presenter.token);
      leave('Presentation ended');
    } else {
      const key =
        location.protocol === 'https:'
          ? 'gateway'
          : prompt(
              'Enter the local presenter key. Only visible annotations are shared.',
            );
      if (!key) return;
      const data = sharedView();
      const response = await post(data, key);
      const { code, token, qr, link } = await response.json();
      presenter = {
        key,
        token,
        link,
        before: structuredClone(draftState()),
        originalUrl: location.href,
        previousDrafts: drafts,
        previousSet: savedSlides,
      };
      drafts = new Map();
      savedSlides = new Set();
      el('qr').src = qr;
      el('joinCode').textContent = code;
      el('joinHint').textContent =
        location.hostname === '127.0.0.1'
          ? 'Local preview only. Phones need a university-hosted link. On this Mac, open the link in another tab.'
          : 'Scan with your camera or enter this code in Join session.';
      sessionCode = code;
      last = data;
      sent = Date.now();
      controls();
      state('Presenting');
      el('joinCard').showModal();
    }
  } catch (error) {
    if (presenter && error.message === '404') leave('Session expired');
    else
      state('Could not update presentation. Check permissions or connection.');
  } finally {
    busy = false;
  }
};

el('showQR').onclick = () => el('joinCard').showModal();
el('doneCard').onclick = () => el('joinCard').close();
el('copyCard').onclick = el('copySession').onclick = async () => {
  const link = presenter.link;
  try {
    await navigator.clipboard.writeText(link);
    state('Join link copied');
    el('joinCard').close();
  } catch {
    prompt('Student link', link);
  }
};

async function read(code) {
  const response = await fetch('live/' + code, {
    cache: 'no-store',
    signal: AbortSignal.timeout(8000),
  });
  if (!response.ok) throw Error(String(response.status));
  return response.json();
}

async function join(input) {
  const code = input.trim().toUpperCase();
  if (!/^[A-Z2-9]{8}$/.test(code))
    return state('Enter an eight-character code');
  busy = true;
  try {
    const view = await read(code);
    sessionCode = code;
    if (adding) el('add').click();
    setTool('pan');
    if (savedSlides.has(slide) && !drafts.get(slide)?.frozen)
      storeDraft(draftState());
    personal = snapshot();
    controls();
    showView(view);
    last = JSON.stringify(view);
    state('Following teacher');
  } catch (error) {
    if (error.message === '404') leave('Session not found or ended');
    else state('Cannot reach presentation');
  } finally {
    busy = false;
  }
}

el('follow').onclick = () => {
  if (!ready) return;
  if (personal) return pause();
  if (!busy) {
    const code = sessionCode || prompt('Enter the teacher’s session code');
    if (code) join(code);
  }
};
el('leave').onclick = () => leave('Session left');

setInterval(async () => {
  if (busy || !ready || (!personal && !presenter)) return;
  busy = true;
  const code = sessionCode;
  try {
    if (personal) {
      const view = await read(code);
      if (!personal || sessionCode !== code) return;
      const data = JSON.stringify(view);
      if (last !== data) showView(view);
      last = data;
      state('Following teacher');
    } else {
      const data = sharedView();
      if (last !== data || Date.now() - sent > 5000) {
        await post(data, presenter.key, presenter.token);
        last = data;
        sent = Date.now();
        state('Presenting');
      }
    }
  } catch (error) {
    if (sessionCode !== code) return;
    if (error.message === '404') leave('Session ended');
    else if (['413', '422'].includes(error.message))
      state('Too many annotations to share');
    else state('Connection interrupted · retrying');
  } finally {
    busy = false;
  }
}, 650);
