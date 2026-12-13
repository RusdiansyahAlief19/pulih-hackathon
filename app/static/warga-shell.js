(() => {
  'use strict';
  const shell = document.querySelector('.warga-shell');
  if (!shell) return;
  const toggle = shell.querySelector('[data-menu-toggle]');
  const close = shell.querySelector('[data-menu-close]');
  const searchToggle = shell.querySelector('[data-search-toggle]');
  const search = shell.querySelector('.public-search');
  const input = shell.querySelector('[data-page-search]');
  const results = shell.querySelector('[data-search-results]');
  let nextResultId = 0;
  const countdown = shell.querySelector('[data-refresh-countdown]');
  if (countdown) {
    let seconds = 60;
    window.setInterval(() => {
      seconds -= 1;
      countdown.textContent = String(Math.max(seconds, 0));
      if (seconds <= 0) window.location.reload();
    }, 1000);
  }
  shell.querySelectorAll('.teks-rekom').forEach(node => {
    const text = node.textContent.trim();
    const items = text.split(/\s+(?=\d+\.\s)/).map(item => item.replace(/^\d+\.\s*/, '').trim()).filter(item => item && item.toLocaleLowerCase('id') !== 'rekomendasi');
    if (items.length < 2) return;
    const list = document.createElement('ol');
    list.className = 'teks-rekom-list';
    items.forEach(item => {
      const entry = document.createElement('li');
      entry.textContent = item;
      list.append(entry);
    });
    node.replaceWith(list);
  });
  const mobile = matchMedia('(max-width: 1100px)');
  const updateMenu = open => {
    shell.classList.toggle('menu-terbuka', open && mobile.matches);
    shell.classList.toggle('menu-tertutup', !open && !mobile.matches);
    toggle?.setAttribute('aria-expanded', String(open));
  };
  updateMenu(!mobile.matches);
  toggle?.addEventListener('click', () => updateMenu(mobile.matches ? !shell.classList.contains('menu-terbuka') : shell.classList.contains('menu-tertutup')));
  close?.addEventListener('click', () => updateMenu(false));
  mobile.addEventListener('change', () => updateMenu(!mobile.matches));
  const rail = shell.querySelector('.side-rail');
  document.addEventListener('click', event => {
    if (!mobile.matches || !shell.classList.contains('menu-terbuka')) return;
    if (rail?.contains(event.target) || toggle?.contains(event.target)) return;
    updateMenu(false);
  });
  searchToggle?.addEventListener('click', () => {
    search.hidden = !search.hidden;
    searchToggle.setAttribute('aria-expanded', String(!search.hidden));
    if (!search.hidden) input?.focus();
  });
  input?.addEventListener('input', () => {
    const query = input.value.trim().toLocaleLowerCase('id');
    results.replaceChildren();
    if (!query) return;
    const blocks = [...document.querySelectorAll('#konten h1, #konten h2, #konten h3, #konten .kartu-gunung, #konten .announcement-card, #konten .info-row.letusan, #konten .daftar-kabar > li, #konten .dusun-row, #konten .sms-strip dl > div')];
    const matches = blocks.filter(block => block.textContent.toLocaleLowerCase('id').includes(query)).slice(0, 8);
    if (!matches.length) {
      const empty = document.createElement('p');
      empty.className = 'search-empty';
      empty.textContent = 'Tidak ada informasi yang cocok.';
      results.append(empty);
      return;
    }
    matches.forEach(block => {
      if (!block.id) block.id = `hasil-cari-${++nextResultId}`;
      const link = document.createElement('a');
      link.className = 'search-result';
      link.href = `#${block.id}`;
      const title = document.createElement('b');
      title.textContent = block.querySelector('.chip, h2, h3, .judul-kabar, .besar-sedang, .level, .dusun-row b, dt')?.textContent.trim() || 'Informasi posko';
      const excerpt = document.createElement('span');
      excerpt.textContent = block.textContent.trim().replace(/\s+/g, ' ').slice(0, 116);
      link.append(title, excerpt);
      link.addEventListener('click', () => {
        search.hidden = true;
        searchToggle.setAttribute('aria-expanded', 'false');
      });
      results.append(link);
    });
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !search.hidden) {
      search.hidden = true;
      searchToggle?.setAttribute('aria-expanded', 'false');
      searchToggle?.focus();
    } else if (event.key === 'Escape' && mobile.matches && shell.classList.contains('menu-terbuka')) {
      updateMenu(false);
      toggle?.focus();
    }
  });
})();
