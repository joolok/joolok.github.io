// Album filter on the home page
const filters = document.querySelector('.filters');
if (filters) {
  filters.hidden = false;
  const choose = (button) => {
    for (const b of filters.children) b.setAttribute('aria-pressed', b === button);
    const tiles = [...document.querySelectorAll('.tile')];
    const wanted = button.dataset.filter;
    for (const t of tiles) {
      t.hidden = Boolean(wanted) && t.dataset.group !== wanted;
      t.classList.remove('wide');
    }
    const shown = tiles.filter((t) => !t.hidden);
    if (shown.length % 2) shown.at(-1).classList.add('wide');
    // Keep the category when switching language
    const anchor = button.dataset.anchor ? `#${button.dataset.anchor}` : '';
    for (const link of document.querySelectorAll('.langs a')) link.href = link.href.split('#')[0] + anchor;
  };
  filters.addEventListener('click', (e) => {
    const button = e.target.closest('button');
    if (!button) return;
    choose(button);
    // Remember the category in the address, so Back and shared links return to it
    history.replaceState(null, '', button.dataset.anchor ? `#${button.dataset.anchor}` : location.pathname + location.search);
  });
  const fromAddress = () => {
    // "#category" opens the category, "#category/album" also returns to that album in it
    const [category, album] = location.hash.slice(1).split('/');
    const button = [...filters.children].find((b) => b.dataset.anchor && b.dataset.anchor === category);
    if (!button) return;
    choose(button);
    const tile = album && [...document.querySelectorAll('.tile')].find((t) => t.dataset.album === album && !t.hidden);
    if (tile) tile.scrollIntoView({ behavior: 'instant', block: 'center' });
    else document.querySelector('#albumit').scrollIntoView({ behavior: 'instant' });
  };
  fromAddress();
  addEventListener('hashchange', fromAddress);
}

// Full-screen photo viewer on album pages
const viewer = document.querySelector('.viewer');
if (viewer) {
  const shots = [...document.querySelectorAll('.shot')];
  const image = viewer.querySelector('img');
  const several = shots.length > 1;
  let current = 0;

  const show = (i) => {
    current = (i + shots.length) % shots.length;
    image.src = shots[current].href;
    image.alt = shots[current].querySelector('img').alt;
    viewer.querySelector('.count').textContent = several ? `${current + 1} / ${shots.length}` : '';
    if (several) new Image().src = shots[(current + 1) % shots.length].href;
  };

  shots.forEach((shot, i) => shot.addEventListener('click', (e) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey) return;
    e.preventDefault();
    show(i);
    viewer.showModal();
  }));
  for (const [name, step] of [['.prev', -1], ['.next', 1]]) {
    const button = viewer.querySelector(name);
    button.hidden = !several;
    button.addEventListener('click', () => show(current + step));
  }
  viewer.querySelector('.close').addEventListener('click', () => viewer.close());
  viewer.addEventListener('close', () => shots[current].focus());
  viewer.addEventListener('keydown', (e) => {
    if (!several) return;
    if (e.key === 'ArrowLeft') show(current - 1);
    if (e.key === 'ArrowRight') show(current + 1);
  });

  let start = null;
  viewer.addEventListener('touchstart', (e) => {
    start = e.touches.length === 1 ? e.touches[0] : null;
  }, { passive: true });
  viewer.addEventListener('touchend', (e) => {
    if (!start || !several || (window.visualViewport?.scale ?? 1) > 1.05) return;
    const dx = e.changedTouches[0].clientX - start.clientX;
    const dy = e.changedTouches[0].clientY - start.clientY;
    if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.5) show(current + (dx < 0 ? 1 : -1));
    start = null;
  });
}
