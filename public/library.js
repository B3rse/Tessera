import { el, config, active, session, v } from './state.js';

// The URL carries the selected slide and collection. Other filters stay in the fragment.
const library = el('library');
const fields = ['organism', 'organ', 'stain', 'category'];
const filters = ['collection', ...fields];
const pageSize = config.pageSize;
const titles = new Map();
const slideTitle = (id) => titles.get(id) || id;
let positions = new Map();
let catalogue = [],
  matches = [],
  page = 0;
const slug = (name) => name.toLowerCase().trim().replace(/\s+/g, '-');

function filterSlides() {
  const words = el('query').value.toLowerCase().trim().split(/\s+/);
  const selected = filters
    .map((key) => [key, el(key).value])
    .filter(([, value]) => value);
  matches = catalogue.filter(
    (row) =>
      words.every((word) => row.search.includes(word)) &&
      selected.every(([key, value]) =>
        key === 'collection'
          ? row.collection.includes(value)
          : row[key] === value,
      ),
  );
  positions = new Map(matches.map((row, index) => [row.id, index]));
  page = 0;
  renderResults();
}

function renderResults() {
  const start = page * pageSize;
  const total = matches.length;
  el('count').textContent = total
    ? total + (total === 1 ? ' slide' : ' slides')
    : 'No matches. Try clearing filters.';
  el('share').hidden = !el('collection').value;
  el('share').textContent = 'Copy collection link';
  el('pages').hidden = total <= pageSize;
  el('backPage').disabled = page === 0;
  el('morePage').disabled = start + pageSize >= total;
  el('page').textContent = page + 1 + ' / ' + Math.ceil(total / pageSize);
  const results = el('results');
  results.replaceChildren();
  if (!library.open) return;
  for (const row of matches.slice(start, start + pageSize)) {
    const card = document.createElement('button');
    card.className = 'specimen';
    card.setAttribute('aria-current', row.id === active.slide);
    const image = new Image();
    image.alt = '';
    image.loading = 'lazy';
    // Level 7 fits in one standard Deep Zoom tile.
    image.onerror = () => {
      image.style.visibility = 'hidden';
    };
    image.src = 'slides/' + row.id + '_files/7/0_0.jpg';
    const title = document.createElement('b');
    title.textContent = row.title;
    const detail = document.createElement('small');
    detail.textContent = fields
      .map((key) => row[key])
      .filter(Boolean)
      .join(' · ');
    const code = document.createElement('small');
    code.textContent = row.id;
    const collection = document.createElement('small');
    collection.className = 'slideCollection';
    collection.textContent = row.collection.join(' · ');
    card.append(image, title, detail, collection, code);
    card.onclick = () => choose(row.id);
    results.append(card);
  }
  results.scrollTop = 0;
}

function choose(id) {
  if (session.personal || active.pending) return;
  // A saved slide may be outside the current library filters.
  if (!positions.has(id)) resetFilters();
  history.replaceState(null, '', slideUrl(id));
  library.close();
  if (active.ready && id === active.slide) updateNavigation();
  else v.raiseEvent('slide-selected', { id });
}

function slideUrl(id) {
  const url = new URL(location.pathname, location.origin);
  url.searchParams.set('slide', id);
  if (el('collection').value)
    url.searchParams.set('collection', slug(el('collection').value));
  const options = new URLSearchParams();
  for (const key of ['query', ...fields]) {
    if (el(key).value) options.set(key, el(key).value);
  }
  if (el('results').classList.contains('rows')) options.set('layout', 'list');
  url.hash = options.toString();
  return url;
}

function updateNavigation() {
  const index = positions.get(active.slide) ?? -1;
  el('position').textContent =
    index < 0 ? '—' : index + 1 + ' / ' + matches.length;
  el('previous').disabled = index <= 0;
  el('next').disabled = index < 0 || index + 1 >= matches.length;
  el('previous').onclick = () => choose(matches[index - 1].id);
  el('next').onclick = () => choose(matches[index + 1].id);
}

function layout(list) {
  el('results').classList.toggle('rows', list);
  el('grid').setAttribute('aria-pressed', !list);
  el('rows').setAttribute('aria-pressed', list);
}

function restoreFilters() {
  const options = new URLSearchParams(location.hash.slice(1));
  const collection = new URLSearchParams(location.search).get('collection');
  const selected = [...el('collection').options].find(
    (o) => slug(o.value) === slug(collection || ''),
  );
  el('collection').value = selected?.value || '';
  for (const key of ['query', ...fields])
    el(key).value = options.get(key) || '';
  layout(options.get('layout') === 'list');
  filterSlides();
  return !!selected;
}

async function openLibrary() {
  const response = await fetch('library.json');
  if (!response.ok) throw Error();
  catalogue = await response.json();
  if (!catalogue.length) {
    el('status').textContent = 'No published slides';
    return;
  }
  for (const row of catalogue) {
    row.title ||= row.id;
    titles.set(row.id, row.title);
    row.collection ||= [];
    row.search = [
      row.id,
      row.title,
      ...fields.map((key) => row[key]),
      ...row.collection,
    ]
      .join(' ')
      .toLowerCase();
  }
  for (const key of filters) {
    const values = new Set(
      catalogue.flatMap((row) => row[key]).filter(Boolean),
    );
    for (const value of [...values].sort())
      el(key).add(new Option(value, value));
    el(key).onchange = filterSlides;
  }
  const valid = restoreFilters();
  const params = new URLSearchParams(location.search);
  const id = params.get('slide') || matches[0]?.id;
  const code = params.get('session');
  const available = valid && positions.has(id);
  if (code) {
    // Keep a usable personal slide even if the link's filters are stale.
    if (!matches.length) resetFilters();
    const fallback = available ? id : matches[0].id;
    if (!available) {
      const url = slideUrl(fallback);
      url.searchParams.set('session', code);
      history.replaceState(null, '', url);
    }
    v.raiseEvent('session-requested', { code, fallback });
    return;
  }
  if (!available) {
    el('status').textContent = !valid
      ? 'Collection unavailable'
      : 'Slide unavailable';
    browse();
    return;
  }
  v.raiseEvent('slide-selected', { id });
}

function browse() {
  if (session.personal || active.pending) return;
  if (!library.open) library.showModal();
  page = Math.floor((positions.get(active.slide) ?? 0) / pageSize);
  renderResults();
  el('results')
    .querySelector('[aria-current=true]')
    ?.scrollIntoView({ block: 'nearest' });
  el('query').focus();
  el('query').select();
}
el('browse').onclick = browse;
el('close').onclick = () => library.close();
library.onclose = restoreFilters;
el('query').oninput = filterSlides;
el('query').onkeydown = (event) => {
  if (event.key === 'Enter' && matches.length) choose(matches[0].id);
};
function resetFilters() {
  for (const key of [...filters, 'query']) el(key).value = '';
  filterSlides();
}
el('reset').onclick = resetFilters;
el('grid').onclick = () => layout(false);
el('rows').onclick = () => layout(true);
el('backPage').onclick = () => {
  page--;
  renderResults();
};
el('morePage').onclick = () => {
  page++;
  renderResults();
};
el('share').onclick = async () => {
  const url = new URL(location.pathname, location.origin);
  url.searchParams.set('collection', slug(el('collection').value));
  try {
    await navigator.clipboard.writeText(url.href);
    el('share').textContent = 'Link copied';
  } catch {
    prompt('Collection link', url.href);
  }
};
document.addEventListener('keydown', (event) => {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault();
    browse();
  }
});

export { slideTitle, choose, updateNavigation, restoreFilters, openLibrary };
