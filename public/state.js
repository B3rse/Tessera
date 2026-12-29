const el = (id) => document.getElementById(id);

async function loadConfig() {
  try {
    const response = await fetch('config.json');
    if (!response.ok) throw Error();
    return Object.freeze(await response.json());
  } catch {
    el('status').textContent = 'Cannot load configuration. Reload to retry.';
    el('browse').disabled = true;
    // Never settle, so no module that imports state.js runs without config.
    return new Promise(() => {});
  }
}
const config = await loadConfig();

const tileOptions = {
  imageLoaderLimit: config.imageLoaderLimit,
  tileRetryMax: 1,
  tileRetryDelay: 1000,
};

// Viewer lifecycle events: slide-selected, slide-changing, slide-ready, slide-failed.
const v = OpenSeadragon({
  id: 'view',
  drawer: 'canvas',
  showNavigationControl: false,
  showNavigator: true,
  navigatorPosition: 'BOTTOM_RIGHT',
  animationTime: 0.45,
  maxZoomPixelRatio: 3,
  ...tileOptions,
});

const active = {
  slide: null,
  credit: null,
  pinsChanged: false,
  item: null,
  notes: [],
  strokes: [],
  pending: null,
  get ready() {
    return !!this.item && !this.pending;
  },
};
const session = { sessionCode: '', presenter: null, personal: null };
const deck = { drafts: new Map(), savedSlides: new Set(), exporting: false };
export { v, el, active, config, session, deck, tileOptions };
