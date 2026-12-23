import { el } from './state.js';
import { openLibrary } from './library.js';
import './session.js';
import './export.js';

openLibrary().catch(() => {
  el('status').textContent = 'Cannot load slide library. Reload to retry.';
});
