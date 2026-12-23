import { config, el } from './state.js';

async function start() {
  try {
    const response = await fetch('config.json');
    if (!response.ok) throw Error();
    const settings = await response.json();
    for (const key of [
      'pageSize',
      'pollMs',
      'heartbeatMs',
      'snapshotMiB',
      'snapshotPixels',
    ]) {
      if (!Number.isSafeInteger(settings[key]) || settings[key] <= 0)
        throw Error();
      config[key] = settings[key];
    }
    Object.freeze(config);
  } catch {
    el('status').textContent = 'Cannot load configuration. Reload to retry.';
    return;
  }

  try {
    // Register the slide and session handlers before opening the first slide.
    await import('./session.js');
    await import('./export.js');
    const { openLibrary } = await import('./library.js');
    await openLibrary();
  } catch {
    el('status').textContent = 'Cannot load slide library. Reload to retry.';
  }
}
start();
