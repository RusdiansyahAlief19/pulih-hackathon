(() => {
  'use strict';
  const shell = document.querySelector('.admin-shell');
  if (!shell) return;
  const toggle = shell.querySelector('[data-staff-menu-toggle]');
  const close = shell.querySelector('[data-staff-menu-close]');
  const mobile = matchMedia('(max-width: 1100px)');
  const setOpen = open => {
    shell.classList.toggle('menu-terbuka', open);
    shell.classList.toggle('menu-tertutup', !open);
    toggle?.setAttribute('aria-expanded', String(open));
  };
  const rail = shell.querySelector('.side-rail-staff');
  setOpen(!mobile.matches);
  toggle?.addEventListener('click', () => setOpen(!shell.classList.contains('menu-terbuka')));
  close?.addEventListener('click', () => setOpen(false));
  mobile.addEventListener('change', () => setOpen(!mobile.matches));
  document.addEventListener('click', event => {
    if (!mobile.matches || !shell.classList.contains('menu-terbuka')) return;
    if (rail?.contains(event.target) || toggle?.contains(event.target)) return;
    setOpen(false);
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && mobile.matches && shell.classList.contains('menu-terbuka')) {
      setOpen(false);
      toggle?.focus();
    }
  });
})();
