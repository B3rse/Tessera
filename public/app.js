import { config, el } from './state.js';

async function start() {
  try {
    const response = await fetch('config.json');
    if (!response.ok) throw Error();
    const settings = await response.json();
    // The server validates the exact keys and limits in config.toml.
    if (
      !settings ||
      settings.constructor !== Object ||
      !Object.keys(settings).length
    )
      throw Error();
    Object.assign(config, settings);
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
