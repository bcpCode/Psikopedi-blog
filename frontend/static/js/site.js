// Small conveniences on top of server-rendered pages. Everything works without
// this file; it only adds reading progress, link copying, YouTube on click and
// closing the menu.

const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');

// Reading progress bar on post pages.
const bar = document.querySelector('[data-progress]');
const article = document.querySelector('.post .prose');
if (bar && article) {
  let queued = false;
  const update = () => {
    queued = false;
    const rect = article.getBoundingClientRect();
    const total = rect.height - window.innerHeight;
    const done = total > 0 ? Math.min(1, Math.max(0, -rect.top / total)) : 1;
    bar.style.transform = `scaleX(${done})`;
  };
  const schedule = () => {
    if (!queued) {
      queued = true;
      requestAnimationFrame(update);
    }
  };
  window.addEventListener('scroll', schedule, { passive: true });
  window.addEventListener('resize', schedule, { passive: true });
  update();
}

// "Copy link" appears only when the browser can copy.
const copyButton = document.querySelector('[data-copy]');
if (copyButton && navigator.clipboard) {
  const status = document.querySelector('[data-copy-status]');
  copyButton.closest('[data-copy-item]').hidden = false;
  copyButton.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(copyButton.dataset.copy);
      copyButton.textContent = 'Kopyalandı ✓';
      if (status) status.textContent = 'Bağlantı panoya kopyalandı.';
    } catch {
      if (status) status.textContent = 'Bağlantı kopyalanamadı.';
    }
  });
}

// YouTube videos load only when the reader asks for them (no third-party
// requests before that). The id was checked by the server when the post was saved.
for (const box of document.querySelectorAll('.video-embed[data-youtube-id]')) {
  const id = box.dataset.youtubeId;
  if (!/^[A-Za-z0-9_-]{11}$/.test(id)) continue;
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'video-play';
  button.textContent = 'Videoyu oynat (YouTube)';
  button.addEventListener('click', () => {
    const frame = document.createElement('iframe');
    frame.src = `https://www.youtube-nocookie.com/embed/${id}?autoplay=1`;
    frame.title = 'YouTube videosu';
    frame.allow = 'accelerometer; autoplay; encrypted-media; gyroscope; picture-in-picture';
    frame.allowFullscreen = true;
    box.replaceChildren(frame);
    box.classList.add('is-playing');
  });
  box.prepend(button);
}

// The category menu closes on Escape and when clicking elsewhere.
for (const menu of document.querySelectorAll('[data-menu]')) {
  document.addEventListener('click', event => {
    if (menu.open && !menu.contains(event.target)) menu.open = false;
  });
  menu.addEventListener('keydown', event => {
    if (event.key === 'Escape' && menu.open) {
      menu.open = false;
      menu.querySelector('summary').focus();
    }
  });
}

// Smooth scrolling to in-page anchors, unless the reader prefers less motion.
if (!reduceMotion.matches) document.documentElement.classList.add('smooth-scroll');
