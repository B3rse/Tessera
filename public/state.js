const config = {};
const el = (id) => document.getElementById(id);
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

const active = {
  slide: null,
  atlas: null,
  pinsChanged: false,
  item: null,
  notes: [],
  strokes: [],
  adding: false,
  pending: null,
  get ready() {
    return !!this.item && !this.pending;
  },
};
const session = { sessionCode: '', presenter: null, personal: null };
const deck = { drafts: new Map(), savedSlides: new Set(), exporting: false };
export { v, el, active, config, session, deck };
