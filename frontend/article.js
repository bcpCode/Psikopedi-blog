import { BRAND_MARK, getCategories, getJSON, renderArticleCard, renderChip, renderCover, renderMeta } from './app.js';

const $ = sel => document.querySelector(sel);
$('[data-brand-mark]').innerHTML = BRAND_MARK;

function showError(message) {
  $('[data-title]').textContent = message;
  $('[data-article]').setAttribute('aria-busy', 'false');
}

async function init() {
  const params = new URLSearchParams(location.search);
  const idOrSlug = params.get('id') || params.get('slug');
  // A preview link from the panel: the post as it is now, whatever its status.
  const preview = params.get('onizleme');
  if (!idOrSlug && !preview) return showError('Yazı bulunamadı.');
  if (preview) {
    const robots = document.createElement('meta');
    robots.name = 'robots';
    robots.content = 'noindex, nofollow';
    document.head.appendChild(robots);
  }

  let article;
  let categories = [];
  try {
    [{ data: article }, categories] = await Promise.all([
      getJSON(preview ? `/api/preview/${encodeURIComponent(preview)}` : `/api/articles/${encodeURIComponent(idOrSlug)}`),
      getCategories().catch(() => []),
    ]);
  } catch (err) {
    console.error(err);
    return showError(preview ? 'Önizleme bağlantısı geçersiz ya da süresi dolmuş.' : 'Bu yazı yüklenemedi ya da artık yayında değil.');
  }
  if (preview) {
    const note = document.createElement('p');
    note.className = 'preview-note';
    note.textContent = 'Önizleme: bu yazı henüz okurlara açık olmayabilir.';
    $('[data-article]').prepend(note);
  }

  document.title = `${article.title} | Psikopedi`;
  document.querySelector('meta[name="description"]').content = article.summary || article.title;
  $('[data-chip]').replaceChildren(renderChip(article.category, categories));
  $('[data-title]').textContent = article.title;
  $('[data-meta]').replaceChildren(renderMeta(article));
  $('[data-cover]').replaceWith(renderCover(article, 'article-cover'));

  const body = $('[data-body]');
  if (window.DOMPurify) {
    body.innerHTML = DOMPurify.sanitize(article.content || article.summary);
  } else {
    // Sanitizer failed to load: show plain text rather than unsanitized HTML.
    body.textContent = article.content || article.summary;
  }
  $('[data-article]').setAttribute('aria-busy', 'false');

  try {
    const { data } = await getJSON(`/api/articles?category=${encodeURIComponent(article.category)}&limit=3`);
    const related = data.filter(a => a.id !== article.id).slice(0, 2);
    if (related.length) {
      $('[data-related-list]').replaceChildren(...related.map(a => renderArticleCard(a, categories)));
      $('[data-related]').hidden = false;
    }
  } catch (err) {
    console.error(err);
  }
}

init();
