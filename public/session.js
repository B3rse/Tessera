import { el, v, active, session, deck, config } from './state.js';
import { setTool } from './drawing.js';
import { snapshot, showView } from './viewer.js';
import {
  renderDeck,
  clearDrafts,
  restoreDraft,
  draftState,
  storeDraft,
} from './deck.js';
import { choose, updateNavigation, restoreFilters } from './library.js';

// Public codes identify rooms. Only the creating tab keeps the write token.
let busy = false,
  last = '',
  sent = 0;
const followComments = new Map();
const state = (message) => (el('state').textContent = message);

function controls() {
  el('code').textContent = session.sessionCode;
  el('present').hidden = !!session.sessionCode && !session.presenter;
  el('present').textContent = session.presenter ? 'Stop presenting' : 'Present';
  el('copySession').hidden = !session.presenter;
  el('showQR').hidden = !session.presenter;
  el('deck').hidden = false;
  renderDeck();
  el('follow').hidden = !!session.presenter;
  el('follow').textContent = session.personal
    ? 'Explore independently'
    : session.sessionCode
      ? 'Resume following'
      : 'Join session';
  el('leave').hidden = !session.sessionCode || !!session.presenter;
  for (const id of ['browse', 'previous', 'next'])
    el(id).inert = !!session.personal || !!active.pending;
  for (const id of ['stage', 'edits', 'nav'])
    el(id).inert = !!session.personal || !active.ready;
  v.setMouseNavEnabled(!session.personal);
  document.body.classList.toggle('following', !!session.personal);
}

v.addHandler('slide-changing', ({ slide }) => {
  if (session.personal) {
    if (active.slide) followComments.set(active.slide, el('comment').value);
    el('comment').value = followComments.get(slide) || '';
  }
  controls();
});

v.addHandler('slide-failed', () => {
  if (session.personal) {
    pause();
    state('Teacher slide unavailable. Following paused.');
  } else controls();
});

let started = false;
function startSync() {
  if (started) return;
  started = true;
  setInterval(sync, config.pollMs);
  el('session').hidden = false;
}

v.addHandler('slide-ready', controls);
v.addOnceHandler('slide-ready', startSync);
v.addHandler('session-requested', async ({ code, fallback }) => {
  startSync();
  await join(code, fallback);
  if (!session.personal) choose(fallback);
});

function pause() {
  if (active.slide) followComments.set(active.slide, el('comment').value);
  const saved = session.personal;
  session.personal = null;
  last = '';
  controls();
  if (saved) {
    el('comment').value = followComments.get(saved.slide) || '';
    showView(saved);
  }
  state('Your view restored');
}

function leave(message) {
  if (session.personal) pause();
  session.sessionCode = last = '';
  followComments.clear();
  if (session.presenter) {
    const { before, originalUrl, previousDrafts, previousSet } =
      session.presenter;
    session.presenter = null;
    el('joinCard').close();
    el('qr').removeAttribute('src');
    el('joinCode').textContent = '';
    clearDrafts();
    deck.drafts = previousDrafts;
    deck.savedSlides = previousSet;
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
  const headers = { 'Content-Type': 'application/json' };
  if (key) headers['X-Presenter'] = key;
  if (token) headers['X-Session-Token'] = token;
  const response = await fetch('live/' + (token ? session.sessionCode : ''), {
    method: 'POST',
    keepalive: data === 'null',
    redirect: 'error',
    signal: AbortSignal.timeout(8000),
    headers,
    body: data,
  });
  if (!response.ok) throw Error(String(response.status));
  return response;
}

window.addEventListener('pagehide', (event) => {
  if (!session.presenter) return;
  // A dropped request is covered by the server's room expiry timer.
  post('null', session.presenter.key, session.presenter.token).catch(() => {});
  if (event.persisted) leave('Presentation ended');
});

async function startPresentation() {
  const campus = location.protocol === 'https:';
  const notice =
    'Students will see visible annotations, including those already on this slide. Comments stay private.';
  let key;
  if (campus) {
    if (!confirm(notice + ' Start presenting?')) return;
  } else {
    key = prompt(notice + ' Enter the local presenter key.');
    if (!key) return;
  }
  const data = sharedView();
  const response = await post(data, key);
  const { code, token, qr, link } = await response.json();
  session.presenter = {
    key,
    token,
    link,
    before: structuredClone(draftState()),
    originalUrl: location.href,
    previousDrafts: deck.drafts,
    previousSet: deck.savedSlides,
  };
  deck.drafts = new Map();
  deck.savedSlides = new Set();
  el('qr').src = qr;
  el('joinCode').textContent = code;
  el('joinHint').textContent =
    location.hostname === '127.0.0.1'
      ? 'Local preview only. Phones need a university-hosted link. On this computer, open the link in another tab.'
      : 'Scan with your camera or enter this code in Join session.';
  session.sessionCode = code;
  last = data;
  sent = Date.now();
  controls();
  state('Presenting');
  el('joinCard').showModal();
}

async function stopPresentation() {
  const { key, token } = session.presenter;
  await post('null', key, token);
  leave('Presentation ended');
}

let stopRequested = false;
async function togglePresentation() {
  if (busy && session.presenter) {
    stopRequested = true;
    state('Stopping presentation…');
    return;
  }
  if (busy || session.personal || (!active.ready && !session.presenter)) return;
  busy = true;
  el('present').disabled = true;
  try {
    if (session.presenter) await stopPresentation();
    else await startPresentation();
  } catch (error) {
    if (session.presenter && error.message === '404') leave('Session expired');
    else
      state('Could not update presentation. Check permissions or connection.');
  } finally {
    busy = false;
    el('present').disabled = false;
  }
}
el('present').onclick = togglePresentation;

el('showQR').onclick = () => el('joinCard').showModal();
el('doneCard').onclick = () => el('joinCard').close();
el('copyCard').onclick = el('copySession').onclick = async () => {
  const link = session.presenter.link;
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

async function join(input, fallback = null) {
  const code = input.trim().toUpperCase();
  if (!/^[A-Z2-9]{8}$/.test(code))
    return state('Enter an eight-character code');
  busy = true;
  try {
    const view = await read(code);
    session.sessionCode = code;
    setTool('pan');
    if (
      active.ready &&
      deck.savedSlides.has(active.slide) &&
      !deck.drafts.get(active.slide)?.frozen
    )
      storeDraft(draftState());
    session.personal = active.ready ? snapshot() : { slide: fallback };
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
  if (!active.ready) return;
  if (session.personal) return pause();
  if (!busy) {
    const code =
      session.sessionCode || prompt('Enter the teacher’s session code');
    if (code) join(code);
  }
};
el('leave').onclick = () => leave('Session left');

async function sync() {
  if (busy || !active.ready || (!session.personal && !session.presenter))
    return;
  busy = true;
  const code = session.sessionCode;
  try {
    if (session.personal) {
      const view = await read(code);
      if (!session.personal || session.sessionCode !== code) return;
      const data = JSON.stringify(view);
      if (last !== data) showView(view);
      last = data;
      state('Following teacher');
    } else {
      const data = sharedView();
      if (last !== data || Date.now() - sent > config.heartbeatMs) {
        await post(data, session.presenter.key, session.presenter.token);
        last = data;
        sent = Date.now();
        state('Presenting');
      }
    }
  } catch (error) {
    if (session.sessionCode !== code) return;
    if (error.message === '404') leave('Session ended');
    else if (['413', '422'].includes(error.message))
      state('Too many annotations to share');
    else state('Connection interrupted · retrying');
  } finally {
    busy = false;
    if (stopRequested) {
      stopRequested = false;
      if (session.presenter) togglePresentation();
    }
  }
}
