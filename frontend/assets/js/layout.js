const MOBILE_LAYOUT = '(max-width: 760px)';

function setupSidebarToggle() {
  const layout = document.querySelector('.app-container, .chat-layout');
  const sidebar = layout?.querySelector('.sidebar, .chat-sidebar');
  const header = layout?.querySelector('.topbar, .chat-header');
  if (!layout || !sidebar || !header) return;

  if (!sidebar.id) sidebar.id = 'app-sidebar';

  const toggle = document.createElement('button');
  toggle.type = 'button';
  toggle.className = 'btn btn-secondary btn-icon sidebar-toggle';
  toggle.textContent = '☰';
  toggle.setAttribute('aria-controls', sidebar.id);
  toggle.setAttribute('aria-expanded', 'true');
  header.insertBefore(toggle, header.firstChild);

  const backdrop = document.createElement('button');
  backdrop.type = 'button';
  backdrop.className = 'sidebar-backdrop';
  backdrop.setAttribute('aria-label', 'Close navigation menu');
  document.body.appendChild(backdrop);

  const mobileQuery = window.matchMedia(MOBILE_LAYOUT);

  function updateToggle() {
    const mobileOpen = document.body.classList.contains('sidebar-open');
    const desktopVisible = !document.body.classList.contains('sidebar-hidden');
    const visible = mobileQuery.matches ? mobileOpen : desktopVisible;
    const label = mobileQuery.matches
      ? (mobileOpen ? 'Close navigation menu' : 'Open navigation menu')
      : (desktopVisible ? 'Hide sidebar' : 'Show sidebar');

    toggle.setAttribute('aria-label', label);
    toggle.setAttribute('title', label);
    toggle.setAttribute('aria-expanded', String(visible));
  }

  function closeMobileSidebar() {
    document.body.classList.remove('sidebar-open');
    updateToggle();
  }

  toggle.addEventListener('click', () => {
    if (mobileQuery.matches) {
      document.body.classList.toggle('sidebar-open');
    } else {
      document.body.classList.toggle('sidebar-hidden');
    }
    updateToggle();
  });

  backdrop.addEventListener('click', closeMobileSidebar);
  sidebar.querySelectorAll('a').forEach((link) => {
    link.addEventListener('click', () => {
      if (mobileQuery.matches) closeMobileSidebar();
    });
  });

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && mobileQuery.matches) closeMobileSidebar();
  });

  mobileQuery.addEventListener('change', () => {
    closeMobileSidebar();
    updateToggle();
  });

  updateToggle();
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', setupSidebarToggle, { once: true });
} else {
  setupSidebarToggle();
}
