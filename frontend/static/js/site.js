// Small conveniences on top of server-rendered pages. Reading works without
// this file; it adds reading progress, link copying, YouTube on click, closing
// the menu, and the two things that need a script: likes and sending comments.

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

// --- Storage that may be missing (private windows, blocked site data) -------

const store = {
  get(key) {
    try { return localStorage.getItem(key); } catch { return null; }
  },
  set(key, value) {
    try { localStorage.setItem(key, value); } catch { /* likes still work for this page view */ }
  },
};

const postJSON = async (url, body) => {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(body),
  });
  let data = null;
  try { data = await res.json(); } catch { /* empty or not JSON */ }
  return { ok: res.ok, status: res.status, data };
};

const errorText = (data, fallback) => {
  const detail = data && data.detail;
  if (typeof detail === 'string') return detail;
  if (detail && typeof detail.message === 'string') return detail.message;
  if (Array.isArray(detail)) return 'Lütfen alanları kontrol et.';
  return fallback;
};

// --- Likes -----------------------------------------------------------------
// The browser keeps a random id (never sent) and sends its SHA-256. No cookie.

const VISITOR_KEY = 'psikopedi-ziyaretci';
const LIKED_KEY = 'psikopedi-begeniler';

let visitorId = store.get(VISITOR_KEY);
async function visitorHash() {
  if (!visitorId) {
    const bytes = crypto.getRandomValues(new Uint8Array(32));
    visitorId = Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
    store.set(VISITOR_KEY, visitorId);
  }
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(visitorId));
  return Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, '0')).join('');
}

const likedPosts = () => {
  try { return new Set(JSON.parse(store.get(LIKED_KEY) || '[]')); } catch { return new Set(); }
};
const saveLiked = set => store.set(LIKED_KEY, JSON.stringify([...set].slice(-500)));

const likeButton = document.querySelector('[data-like]');
if (likeButton && window.crypto && crypto.subtle) {
  const postId = Number(likeButton.dataset.like);
  const countEl = likeButton.querySelector('[data-like-count]');
  const labelEl = likeButton.querySelector('[data-like-label]');
  const status = document.querySelector('[data-like-status]');
  const show = (liked, count) => {
    likeButton.setAttribute('aria-pressed', String(liked));
    labelEl.textContent = liked ? 'Beğendin' : 'Beğen';
    countEl.textContent = String(count);
  };
  let liked = likedPosts().has(postId);
  let count = Number(countEl.textContent) || 0;
  show(liked, count);
  document.querySelector('[data-like-static]')?.setAttribute('hidden', '');
  likeButton.hidden = false;

  let busy = false;
  likeButton.addEventListener('click', async () => {
    if (busy) return;
    busy = true;
    const before = { liked, count };
    liked = !liked;
    count = Math.max(0, count + (liked ? 1 : -1));
    show(liked, count); // at once; undone below if the server refuses
    try {
      const res = await postJSON(`/api/posts/${postId}/like`, { visitor: await visitorHash(), liked });
      if (!res.ok) throw new Error(errorText(res.data, 'Beğeni kaydedilemedi.'));
      count = res.data.count;
      show(liked, count);
      const set = likedPosts();
      if (liked) set.add(postId); else set.delete(postId);
      saveLiked(set);
      if (status) status.textContent = liked ? 'Beğendin.' : 'Beğeni geri alındı.';
    } catch (err) {
      ({ liked, count } = before);
      show(liked, count);
      if (status) status.textContent = err.message || 'Beğeni kaydedilemedi.';
    } finally {
      busy = false;
    }
  });
}

// --- Comments ----------------------------------------------------------------

const form = document.querySelector('[data-comment-form]');
if (form) {
  const fields = form.querySelector('[data-comment-fields]');
  const status = form.querySelector('[data-comment-status]');
  const nameInput = form.elements.namedItem('name');
  const bodyInput = form.elements.namedItem('body');
  const parentInput = form.elements.namedItem('parent_id');
  const replying = form.querySelector('[data-replying]');
  const NAME_KEY = 'psikopedi-takma-ad';
  fields.disabled = false;
  nameInput.value = store.get(NAME_KEY) || '';

  // Replies: one level, to the comment whose "Yanıtla" was pressed.
  for (const button of document.querySelectorAll('[data-reply-to]')) {
    button.hidden = false;
    button.addEventListener('click', () => {
      parentInput.value = button.dataset.replyTo;
      replying.querySelector('[data-replying-text]').textContent = `${button.dataset.replyName} adlı okura yanıt veriyorsun.`;
      replying.hidden = false;
      bodyInput.focus();
    });
  }
  form.querySelector('[data-reply-cancel]').addEventListener('click', () => {
    parentInput.value = '';
    replying.hidden = true;
  });

  // Cloudflare Turnstile loads only once someone starts writing.
  const siteKey = form.dataset.botKey;
  let botToken = null;
  let botWidget = null;
  const loadBotCheck = () => {
    if (!siteKey || document.querySelector('script[data-turnstile]')) return;
    window.psikopediTurnstile = () => {
      botWidget = window.turnstile.render(form.querySelector('[data-bot-widget]'), {
        sitekey: siteKey,
        language: 'tr',
        callback: token => { botToken = token; },
        'expired-callback': () => { botToken = null; },
      });
    };
    const script = document.createElement('script');
    script.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit&onload=psikopediTurnstile';
    script.async = true;
    script.dataset.turnstile = '';
    document.head.append(script);
  };
  form.addEventListener('focusin', loadBotCheck, { once: true });

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    if (siteKey && !botToken) {
      loadBotCheck();
      status.textContent = 'Robot doğrulaması sürüyor; birkaç saniye sonra yeniden gönder.';
      return;
    }
    const button = form.querySelector('button[type=submit]');
    button.disabled = true;
    status.textContent = 'Gönderiliyor…';
    try {
      const res = await postJSON(`/api/posts/${form.dataset.post}/comments`, {
        name: nameInput.value,
        body: bodyInput.value,
        parent_id: parentInput.value ? Number(parentInput.value) : null,
        form_token: form.elements.namedItem('form_token').value,
        website: form.elements.namedItem('website').value,
        bot_token: botToken,
      });
      if (!res.ok) {
        status.textContent = res.status === 429
          ? 'Çok sık yorum gönderdin; biraz sonra yeniden dene.'
          : errorText(res.data, 'Yorum gönderilemedi.');
        return;
      }
      store.set(NAME_KEY, nameInput.value.trim());
      bodyInput.value = '';
      parentInput.value = '';
      replying.hidden = true;
      status.textContent = res.data.message;
    } catch {
      status.textContent = 'Bağlantı kurulamadı; yeniden dene.';
    } finally {
      button.disabled = false;
      if (botWidget !== null && window.turnstile) {
        window.turnstile.reset(botWidget); // a token is good for one comment
        botToken = null;
      }
    }
  });
}

// --- Reads -----------------------------------------------------------------
// One small request once the post has been open for a few seconds (bots that
// run no scripts and readers who leave at once are not counted). No cookie.

const viewed = document.querySelector('[data-view]');
if (viewed) {
  setTimeout(() => {
    if (document.visibilityState !== 'visible') return;
    fetch(`/api/posts/${viewed.dataset.view}/view`, { method: 'POST', keepalive: true }).catch(() => {});
  }, 4000);
}
