# Psikopedi: Gerçek Bir Blog Platformuna Dönüşüm Planı

Bu plan zamana değil hedeflere göre yazıldı. Her hedefin amacı, yapılacakları ve "bitti" sayılması için kabul kriterleri var. Bir hedef ancak kabul kriterlerinin hepsi sağlandığında kapanır. Sıralama bağımlılıklara göre; bağımsız olanlar paralel ilerleyebilir.

**Müşterinin istekleri, kısaca:**

1. Mevcut UI beğenildi; kimliği korunacak ama site daha çok "blog" gibi görünmeli.
2. Arka planda güvenlik öncelikli.
3. Yazar yazılarını rahatça hazırlayıp kontrol edip yayınlayabilmeli; metin ve resimleri istediği gibi düzenleyebilmeli.
4. Yazılar öne çıkarılabilmeli.
5. Okurlar giriş yaparak beğenebilmeli ve yorum yazabilmeli.
6. Veritabanı gerçek, güvenli ve kullanışlı olmalı.
7. SEO ve profesyonel bir blogda olması gereken her şey.

---

## İçindekiler

- [1. Mevcut durum](#1-mevcut-durum)
- [2. Hedef mimari ve temel kararlar](#2-hedef-mimari-ve-temel-kararlar)
- [3. Veri modeli](#3-veri-modeli)
- [4. URL yapısı](#4-url-yapısı)
- [5. Hedefler](#5-hedefler)
  - [H0 · Kararlar ve çalışma düzeni](#h0--kararlar-ve-çalışma-düzeni)
  - [H1 · Gerçek veritabanı ve altyapı temeli](#h1--gerçek-veritabanı-ve-altyapı-temeli)
  - [H2 · Kullanıcılar, kimlik doğrulama ve yetki](#h2--kullanıcılar-kimlik-doğrulama-ve-yetki)
  - [H3 · İçerik modeli ve yayın akışı](#h3--içerik-modeli-ve-yayın-akışı)
  - [H4 · Medya yönetimi](#h4--medya-yönetimi)
  - [H5 · Yönetim paneli ve editör deneyimi](#h5--yönetim-paneli-ve-editör-deneyimi)
  - [H6 · Sunucu tarafı render ve blog arayüzü](#h6--sunucu-tarafı-render-ve-blog-arayüzü)
  - [H7 · Etkileşim: beğeni, yorum, bülten](#h7--etkileşim-beğeni-yorum-bülten)
  - [H8 · SEO ve keşfedilebilirlik](#h8--seo-ve-keşfedilebilirlik)
  - [H9 · Güvenlik sertleştirme ve KVKK uyumu](#h9--güvenlik-sertleştirme-ve-kvkk-uyumu)
  - [H10 · Operasyon ve yayına alma](#h10--operasyon-ve-yayına-alma)
  - [H11 · Teslim ve sonrası](#h11--teslim-ve-sonrası)
- [6. Hedefler arası bağımlılıklar](#6-hedefler-arası-bağımlılıklar)
- [7. Müşteriye sorulacaklar](#7-müşteriye-sorulacaklar)
- [8. Riskler](#8-riskler)
- [9. Kapsam dışı (şimdilik)](#9-kapsam-dışı-şimdilik)
- [10. Çalışma kuralları](#10-çalışma-kuralları)

---

## 1. Mevcut durum

### Korunacak iyi taraflar

- **Test kültürü:** 43 test, her test kendi geçici veritabanında. CI'da Ruff, Python 3.11–3.13 matrisi, Docker smoke testi ve 100 eşzamanlı istekli yük testi var.
- **Kapalı başlayan admin API'si** (`backend/security.py`): ayar yoksa 503. Kullanıcı adı yanlış olsa da sahte bcrypt kontrolüyle süre eşitleniyor.
- **Güvenlik başlıkları** (`backend/headers.py`): CSP, `X-Frame-Options`, `Referrer-Policy`, isteğe bağlı HSTS.
- **Türkçe slug üretimi** (`backend/utils.py`): `İ` → `i` sorunu çözülmüş.
- **Görsel kimlik:** kalın mürekkep çizgileri, sert gölgeler, pastel kategori renkleri ve projeye özel çizilmiş SVG karakterler (`frontend/illustrations.js`). Müşteri bunu beğendi; yeni tasarım bunun üstüne kurulacak.
- **Yük testi dersi:** okuma uç noktaları transaction'ı yanıt serileştirilmeden önce kapatıyor (`routers/articles.py`). Bu desen korunmalı.

### Eksikler ve sorunlar

| Alan | Sorun | Nerede |
|---|---|---|
| SEO | Sayfalar istemci tarafında render ediliyor. Arama motoru yazı sayfasında başlık olarak "Yükleniyor…" ve sabit "Psikopedi yazısı" açıklamasını görüyor. | `frontend/article.html`, `article.js` |
| SEO | URL'ler `article.html?id=slug` biçiminde; temiz URL, canonical, Open Graph, yapılandırılmış veri, sitemap, robots.txt, RSS yok. | genel |
| İçerik akışı | Taslak yok. Oluşturulan her yazı anında yayında; zamanlanmış yayın, önizleme, revizyon yok. | `routers/admin.py`, `repository.list_articles` |
| İçerik | Kategoriler kodda sabit; etiket, yazar profili, öne çıkarma yok. | `backend/categories.py` |
| Güvenlik | Yazı HTML'i yalnızca tarayıcıda, CDN'den yüklenen DOMPurify ile temizleniyor. API ham HTML döndürüyor. Birden fazla yazar olunca sunucu tarafında temizleme şart. | `article.js` |
| Güvenlik | Tek admin `.env` içinde; kullanıcı tablosu, roller, oturum iptali, 2FA, denetim kaydı yok. | `config.py`, `security.py` |
| Güvenlik | Hız sınırı işlem belleğinde; yalnızca giriş için var, birden fazla süreçte çalışmaz. | `ratelimit.py` |
| Güvenlik / performans / KVKK | GSAP, DOMPurify ve Google Fonts üçüncü taraf CDN'lerden geliyor. Ziyaretçi IP'si üçüncü taraflara gidiyor ve CSP'de dış kaynak izinleri gerekiyor. | `index.html`, `headers.py` |
| Veri | Varsayılan SQLite ve elle yazılmış "eksik kolonu ekle" göçü var; Alembic yok. Render ücretsiz planda disk her deploy'da siliniyor. | `database.py`, `render.yaml` |
| Arama | `ILIKE '%q%'` her sorguda tüm içeriği tarıyor. SQLite'ta Türkçe büyük/küçük harf eşleşmesi bozuk (`İ`/`i`, `I`/`ı`). | `repository.list_articles` |
| Görseller | `image_url` herhangi bir dış URL, `http://` dahil (karışık içerik). Yükleme, boyutlandırma, alt metin yok. | `schemas.py` |
| Kullanılabilirlik | Ana sayfada sayfalama yok (12 yazı sınırı). "Rastgele yazı" 100 yazı çekip içinden seçiyor. 404/500 sayfası yok. | `home.js` |
| Blog hissi | Ana sayfa bir tanıtım sayfası gibi: kategori kartları üstte, ardından ekranı kaplayan bir hero. Yazı sayfasında kapak illüstrasyonu ekranın tamamını alıyor; yazar kutusu, içindekiler, paylaşım, yorum yok. | `index.html`, `style.css` |
| Hukuki | Gizlilik, KVKK aydınlatma metni, çerez politikası, kullanım şartları yok. | footer |
| Psikoloji içeriği | Google'ın YMYL (sağlık) içerik beklentileri karşılanmıyor: yazar uzmanlığı, uzman onayı, kaynakça, güncellenme tarihi, kriz yönlendirmesi yok. | genel |

---

## 2. Hedef mimari ve temel kararlar

```mermaid
flowchart LR
    U[Okur / Yazar] -->|HTTPS| C[Caddy<br/>TLS, sıkıştırma, statik önbellek]
    C --> A[FastAPI uygulaması]
    C -->|"/media"| S[("Nesne depolama<br/>S3 uyumlu veya disk")]
    subgraph Uygulama
        A --> T["Jinja2 şablonları<br/>herkese açık site, SSR"]
        A --> API["/api/v1 JSON<br/>beğeni, yorum, panel"]
        A --> P["/panel<br/>Vite ile derlenmiş editör SPA"]
    end
    A --> PG[(PostgreSQL 17)]
    A --> R[(Redis<br/>hız sınırı, önbellek, iş kuyruğu)]
    W[Arka plan işçisi<br/>e-posta, görsel işleme, zamanlanmış yayın] --> PG
    W --> R
    W --> S
    W --> M[SMTP sağlayıcısı]
```

Her karar gerekçesiyle aşağıda. H0'da müşteriyle teyit edilecek; değişirse plan güncellenir.

| # | Karar | Gerekçe | Elenen alternatif |
|---|---|---|---|
| K1 | **FastAPI + SQLAlchemy 2 korunur.** | Çalışan, testli bir temel var; yeniden yazmak kazanç getirmez. | Django: admin paneli hazır gelir ama tüm kod ve testler çöpe gider. |
| K2 | **Herkese açık site Jinja2 ile sunucuda render edilir (SSR).** JavaScript yalnızca etkileşim için (beğeni, yorum, arama önerisi, okuma ilerlemesi). | SEO'nun ön koşulu: arama motoru ve sosyal medya önizlemeleri tam HTML görmeli. Ayrı bir Node sunucusu gerektirmez, tek süreç kalır. | Next.js/Astro: ikinci bir runtime ve deploy; bu ölçek için gereksiz karmaşıklık. |
| K3 | **PostgreSQL 17.** Göçler Alembic ile, sürücü psycopg 3. | Çok kullanıcılı yazma (yorum, beğeni), JSONB, Türkçe tam metin arama (`turkish` yapılandırması), ICU `tr-TR` sıralama, satır kilitleme, olgun yedekleme araçları. | SQLite: tek yazar için iyiydi; yorum ve beğeniyle eşzamanlı yazma artar. |
| K4 | **Tarayıcıda oturum, JWT yerine sunucu tarafı oturumla yönetilir.** `__Host-` önekli, `HttpOnly`, `Secure`, `SameSite=Lax` çerez; oturum DB'de saklanır (token'ın yalnızca hash'i). | Oturum anında iptal edilebilir ("tüm cihazlardan çık", şifre değişince düşür). Token JavaScript'e görünmez, XSS ile çalınamaz. | localStorage'da JWT: XSS ile çalınabilir ve iptal edilemez. |
| K5 | **Parola hash'i Argon2id** (`argon2-cffi`). Eski bcrypt hash'leri girişte otomatik yükseltilir. | OWASP'ın bugünkü ilk önerisi. | bcrypt kalabilir ama 72 bayt sınırı ve düşük bellek maliyeti var. |
| K6 | **Editör: Tiptap (ProseMirror).** İçerik iki biçimde saklanır: düzenleme için JSON (`content_json`), gösterim için sunucuda üretilip `nh3` ile temizlenmiş HTML (`content_html`). | Görsel hizalama/boyut/altyazı, alıntı, kutucuk ("Not", "Uyarı") gibi özel bloklar eklenebilir. Ham HTML yapıştırma riskini ortadan kaldırır. | Markdown: yazar teknik değilse zor. Quill: özel blok desteği zayıf. |
| K7 | **Yönetim paneli ayrı bir SPA** (`/panel`): Vite + TypeScript + React + Tiptap. Aynı origin'den servis edilir, aynı çerez oturumunu kullanır. CORS gerekmez. | Zengin editör, sürükle-bırak, otomatik kayıt gibi etkileşimler SSR ile zahmetli. Tiptap'in en olgun entegrasyonu React. Herkese açık siteye React yüklenmez. | Hazır headless CMS (Strapi, Directus, Payload): ikinci bir sistem, ikinci bir veritabanı şeması ve güvenlik yüzeyi. |
| K8 | **Redis**: hız sınırı, kısa süreli önbellek ve `arq` iş kuyruğu (e-posta, görsel işleme, zamanlanmış yayın). | Hız sınırını süreçler arası ortak yapar; uzun işleri istekten ayırır. | Postgres tabanlı kuyruk: bir servis eksik olurdu ama hız sınırı için yine ortak bir depo gerekir. |
| K9 | **Görseller sunucuda işlenir**: Pillow ile yeniden kodlanır (EXIF/GPS silinir), WebP varyantları (480/960/1600 px) üretilir, `srcset` ile sunulur. SVG yüklemesi kabul edilmez. Depolama S3 uyumlu (Cloudflare R2 vb.) ya da kalıcı disk. | Güvenlik (polyglot dosyalar, konum sızıntısı) ve performans (LCP). | Dış URL ile görsel: kırık bağlantılar, karışık içerik, kontrol yok. |
| K10 | **Üçüncü taraf CDN kaldırılır.** Fontlar ve JS kendi sunucumuzdan, hash'li dosya adlarıyla ve uzun önbellekle servis edilir. | KVKK (IP aktarımı), performans, sıkı CSP. | Google Fonts: Avrupa'da IP aktarımı gerekçesiyle dava konusu oldu. |
| K11 | **Gizlilik dostu analitik** (kendi sunucumuzda Umami ya da Plausible, çerezsiz). Görüntülenme sayısı sunucuda, IP'nin günlük tuzlu hash'iyle tekilleştirilerek tutulur. | Çerez onayı gerektirmez, kişisel veri biriktirmez. | Google Analytics: çerez onayı ve yurt dışı aktarımı gerektirir. |
| K12 | **Barındırma:** Docker Compose ile tek bir VPS (app, worker, postgres, redis, caddy) ya da yönetilen Postgres ile bir PaaS. Render ücretsiz planı **üretimde kullanılmaz.** | Ücretsiz planda disk siliniyor ve uygulama uykuya geçiyor. | Kesin seçim müşterinin bütçesine göre H0'da yapılır. |

---

## 3. Veri modeli

PostgreSQL üzerinde, tüm değişiklikler Alembic göçüyle. Zaman damgaları `timestamptz` (UTC), metin aramaları için `citext` ve `unaccent` eklentileri.

```mermaid
erDiagram
    users ||--o{ sessions : "oturum"
    users ||--o{ email_tokens : "doğrulama/sıfırlama"
    users ||--o| author_profiles : "yazar ise"
    users ||--o{ posts : "yazar"
    users ||--o{ comments : "yazar"
    users ||--o{ likes : "beğenir"
    users ||--o{ bookmarks : "kaydeder"
    posts ||--o{ bookmarks : "kaydedilir"
    categories ||--o{ posts : "kategori"
    posts ||--o{ post_tags : "etiketler"
    tags ||--o{ post_tags : "yazılar"
    posts ||--o{ post_revisions : "sürümler"
    posts ||--o{ post_sources : "kaynakça"
    posts ||--o{ slug_redirects : "eski adresler"
    posts ||--o{ comments : "yorumlar"
    posts ||--o{ likes : "beğeniler"
    posts ||--o{ post_views_daily : "okunma"
    media ||--o{ posts : "kapak / OG"
    comments ||--o{ comments : "yanıt"
    comments ||--o{ comment_reports : "şikâyet"
    users ||--o{ audit_log : "eylem"
```

| Tablo | Önemli alanlar | Notlar |
|---|---|---|
| `users` | `email` (citext, benzersiz), `email_verified_at`, `password_hash`, `display_name`, `username` (benzersiz), `avatar_media_id`, `role` (`reader` · `author` · `editor` · `admin`), `status` (`active` · `suspended` · `deleted`), `totp_secret_enc`, `last_login_at` | Silinen hesap anonimleştirilir, satır kalır (yorum bütünlüğü). |
| `sessions` | `token_hash` (SHA-256), `user_id`, `created_at`, `expires_at`, `last_seen_at`, `user_agent`, `ip_hash`, `revoked_at` | Token'ın kendisi saklanmaz. |
| `email_tokens` | `purpose` (`verify` · `reset` · `change_email`), `token_hash`, `expires_at`, `used_at` | Tek kullanımlık, kısa ömürlü. |
| `author_profiles` | `user_id`, `title` (ör. "Uzm. Klinik Psikolog"), `credentials`, `bio`, `social_links` (JSONB) | YMYL güven sinyali; `/yazar/{username}` sayfası. |
| `categories` | `slug`, `name`, `description`, `color`, `illustration_key`, `sort_order`, `meta_title`, `meta_description` | Paneldeki yönetim ekranından düzenlenir; mevcut 5 kategori ve çizimleri taşınır. |
| `tags`, `post_tags` | `slug`, `name` | Çoka çok ilişki. |
| `posts` | `slug`, `title`, `excerpt`, `content_json` (JSONB), `content_html`, `status` (`draft` · `in_review` · `scheduled` · `published` · `archived`), `published_at`, `scheduled_at`, `author_id`, `reviewer_id`, `reviewed_at`, `category_id`, `cover_media_id`, `is_featured`, `featured_rank`, `allow_comments`, `meta_title`, `meta_description`, `canonical_url`, `og_media_id`, `noindex`, `reading_minutes`, `like_count`, `comment_count`, `view_count`, `search_vector` (tsvector, GIN indeksli), `deleted_at` | Sayaçlar denormalize, tetikleyici ya da transaction içinde güncellenir. Kısmi indeks: `WHERE status = 'published'`. |
| `post_revisions` | `post_id`, `editor_id`, `title`, `content_json`, `created_at` | Her kayıtta (otomatik kayıt dahil, birleştirerek) sürüm; geri alma. |
| `post_sources` | `post_id`, `position`, `citation`, `url` | Kaynakça; YMYL için önemli. |
| `slug_redirects` | `old_slug` (benzersiz), `post_id` | Slug değişince eski URL 301 ile yönlenir. |
| `media` | `uploader_id`, `storage_key`, `mime`, `width`, `height`, `bytes`, `sha256`, `alt`, `caption`, `credit`, `focal_x`, `focal_y`, `variants` (JSONB) | Aynı dosya iki kez yüklenmez (`sha256`). |
| `likes` | birincil anahtar (`user_id`, `post_id`), `created_at` | Kullanıcı başına bir beğeni, DB kısıtıyla garanti. |
| `comments` | `post_id`, `user_id`, `parent_id` (tek seviye yanıt), `body`, `status` (`pending` · `approved` · `rejected` · `spam`), `edited_at`, `deleted_at`, `ip_hash` | Gövde düz metin; sunucuda kaçışlanır, bağlantılar `rel="nofollow ugc"`. |
| `comment_reports` | `comment_id`, `reporter_id`, `reason` | (`comment_id`, `reporter_id`) benzersiz. |
| `bookmarks` | (`user_id`, `post_id`) | "Kaydettiklerim". |
| `newsletter_subscribers` | `email`, `status`, `confirm_token_hash`, `consent_at`, `consent_text_version`, `unsubscribed_at` | Çift onaylı abonelik; rıza kanıtı saklanır. |
| `pages` | `slug`, `title`, `content_json`, `content_html`, `updated_at` | Hakkında, İletişim, KVKK, Gizlilik vb. panelden düzenlenir. |
| `site_settings` | anahtar/değer (JSONB) | Site başlığı, sosyal hesaplar, ana sayfa düzeni, duyuru bandı. |
| `post_views_daily` | (`post_id`, `day`), `count` | "En çok okunanlar" için; kişisel veri tutmaz. |
| `audit_log` | `actor_id`, `action`, `target_type`, `target_id`, `diff` (JSONB), `ip_hash`, `created_at` | Yalnızca eklenir; yönetici bile silemez. |

---

## 4. URL yapısı

| Yol | Sayfa |
|---|---|
| `/` | Ana sayfa: öne çıkanlar, son yazılar, popüler yazılar, kategoriler |
| `/yazi/{slug}` | Yazı |
| `/kategori/{slug}` · `/etiket/{slug}` · `/yazar/{username}` | Liste sayfaları (`?sayfa=2` ile sayfalama) |
| `/ara?q=` | Arama sonuçları (`noindex`) |
| `/arsiv` | Tüm yazılar, aylara göre |
| `/hakkinda` · `/iletisim` · `/gizlilik` · `/kvkk` · `/cerez-politikasi` · `/kullanim-kosullari` · `/yorum-kurallari` | Sabit sayfalar |
| `/giris` · `/kayit` · `/sifremi-unuttum` · `/sifre-sifirla` · `/eposta-dogrula` | Kimlik sayfaları |
| `/hesabim` · `/hesabim/kaydettiklerim` · `/hesabim/guvenlik` | Okur hesabı |
| `/panel/...` | Yönetim paneli (SPA) |
| `/feed.xml` · `/kategori/{slug}/feed.xml` | RSS / Atom |
| `/sitemap.xml` · `/robots.txt` · `/.well-known/security.txt` | Teknik |
| `/api/v1/...` | JSON API |
| `/article.html?id=x` | 301 ile `/yazi/x` adresine (eski bağlantılar kırılmasın) |

---

## 5. Hedefler

Her hedef ayrı dal ve PR'larla ilerler. Bir hedef, "Kabul kriterleri" listesinin tamamı sağlanınca kapanır.

### H0 · Kararlar ve çalışma düzeni

**Amaç:** Belirsizlikleri işe başlamadan kapatmak ve tekrar edilebilir bir çalışma düzeni kurmak.

- [ ] [Müşteriye sorulacaklar](#7-müşteriye-sorulacaklar) yanıtlansın; [temel kararlar](#2-hedef-mimari-ve-temel-kararlar) teyit edilsin ya da güncellensin.
- [ ] Alan adı, barındırma, e-posta sağlayıcısı ve depolama seçilsin; hesaplar müşterinin adına açılsın (sahiplik müşteride kalmalı).
- [ ] GitHub: `main` dalı korunsun (PR zorunlu, CI geçmeli), Dependabot açılsın, issue şablonları eklensin, her hedef bir milestone olsun.
- [ ] Ortamlar tanımlansın: `local` (Docker Compose), `staging`, `production`; her biri için ayrı gizli anahtarlar.
- [ ] `CONTRIBUTING.md`: dal adlandırma, commit biçimi, PR kontrol listesi.
- [ ] Mevcut 8 örnek yazının kalıp kalmayacağı ve gerçek içeriğin nereden geleceği netleşsin.

**Kabul kriterleri**
- Bölüm 7'deki her soru yanıtlanmış ve bu dosyaya işlenmiş.
- `main`'e doğrudan push engelli; CI geçmeyen PR birleştirilemiyor.

---

### H1 · Gerçek veritabanı ve altyapı temeli

**Amaç:** Uygulamanın gerçek bir PostgreSQL üzerinde, göçlerle yönetilen bir şemayla çalışması; yerelde tek komutla ayağa kalkması.

- [ ] `compose.yaml`: `app`, `worker`, `postgres:17`, `redis:7`, `caddy`. Postgres ve Redis için sağlık kontrolleri ve kalıcı volume'ler.
- [ ] Alembic kurulsun; mevcut şema ilk göç olsun. `add_missing_columns` ve `create_all` kaldırılsın. Göçler deploy sırasında ayrı bir adımda çalışsın (uygulama açılışında değil).
- [ ] psycopg 3 ve bağlantı havuzu ayarları; uygulama DB kullanıcısı yalnızca kendi şemasında DML yetkili, DDL'i yalnızca göç kullanıcısı yapabilsin.
- [ ] Eklentiler: `citext`, `unaccent`, `pg_trgm`. Türkçe sıralama için ICU `tr-TR-x-icu` collation.
- [ ] Ayarlar yeniden düzenlensin: `pydantic-settings` ile ortam bazlı, eksik kritik ayarda uygulama açılmasın (fail fast). `SECRET_KEY` en az 32 bayt olmalı.
- [ ] Testler gerçek PostgreSQL'e karşı çalışsın: CI'da `services: postgres`, yerelde Compose. Her test transaction içinde koşup geri alınsın (hızlı izolasyon).
- [ ] Mevcut SQLite verisini (8 yazı) yeni şemaya taşıyan tek seferlik betik.
- [ ] `seed` komutu yalnızca `local`/`staging`'de çalışsın; üretimde örnek veri asla oluşmasın.
- [ ] Yönetim komutları için bir CLI (`python -m backend.cli`): `create-admin`, `seed`, `reindex-search`, `rotate-sessions`.
- [ ] Yedekleme betiği taslağı (`pg_dump`, şifreli, sıkıştırılmış); geri yükleme provası H10'da.

**Kabul kriterleri**
- `docker compose up` ile boş bir makinede site ve DB ayağa kalkıyor.
- `alembic upgrade head` boş bir DB'de ve taşınan veride hatasız çalışıyor; `alembic downgrade -1` son göçü geri alabiliyor.
- Tüm testler PostgreSQL üzerinde yeşil; CI'da SQLite kalmadı.
- Yük testi (100 eşzamanlı istek, 2000 istek) PostgreSQL üzerinde sıfır hatayla geçiyor.

---

### H2 · Kullanıcılar, kimlik doğrulama ve yetki

**Amaç:** Okurların kayıt olup giriş yapabilmesi; yazar, editör ve yöneticilerin rol bazlı, güvenli biçimde çalışabilmesi.

**Kayıt ve giriş**
- [ ] Kayıt: e-posta, kullanıcı adı, parola. Parola en az 10 karakter, üst sınır 128; yaygın parolalar listesine karşı kontrol. İsteğe bağlı: HIBP k-anonimlik ile sızmış parola kontrolü.
- [ ] E-posta doğrulama zorunlu (doğrulanmamış hesap yorum yapamaz, beğenebilir).
- [ ] "Şifremi unuttum": tek kullanımlık token, 30 dakika ömür. Yanıt her durumda aynı ("hesap varsa e-posta gönderdik"), böylece hesap varlığı sızmaz.
- [ ] Giriş: oturum çerezi (K4). Girişte oturum kimliği yenilenir (session fixation'a karşı). "Beni hatırla" 30 gün, aksi halde tarayıcı oturumu.
- [ ] Parola değişince ve "tüm cihazlardan çık" seçilince diğer oturumlar iptal edilir. `/hesabim/guvenlik` sayfasında aktif oturumlar listelenir.
- [ ] Argon2id (K5); bcrypt hash'leri girişte yükseltilir.
- [ ] İsteğe bağlı: Google ile giriş (OIDC, `state` + PKCE). Müşteri isterse.

**Yetki**
- [ ] Roller ve izinler tek bir yerde tanımlansın:

  | İzin | reader | author | editor | admin |
  |---|:-:|:-:|:-:|:-:|
  | Beğeni, yorum, kaydetme | ✓ | ✓ | ✓ | ✓ |
  | Kendi taslağını yazma, incelemeye gönderme | | ✓ | ✓ | ✓ |
  | Her yazıyı düzenleme, yayınlama, öne çıkarma | | | ✓ | ✓ |
  | Yorum moderasyonu | | | ✓ | ✓ |
  | Kategori, etiket, sabit sayfa yönetimi | | | ✓ | ✓ |
  | Kullanıcı ve rol yönetimi, site ayarları, denetim kaydı | | | | ✓ |

- [ ] Nesne düzeyinde kontrol: yazar yalnızca kendi yazısını düzenleyebilir; kontrol sorgu katmanında yapılır, yalnızca arayüzde değil.
- [ ] Personel rolleri (author ve üstü) için TOTP iki aşamalı doğrulama **zorunlu**; tek kullanımlık kurtarma kodları.
- [ ] `.env` içindeki tek admin yerine `create-admin` CLI komutu. `ADMIN_*` değişkenleri kaldırılır.

**Kötüye kullanıma karşı**
- [ ] Redis tabanlı hız sınırı; IP ve hesap bazında: giriş, kayıt, şifre sıfırlama, e-posta yeniden gönderme, yorum, beğeni.
- [ ] Kayıt ve şifre sıfırlama formunda bot koruması (Cloudflare Turnstile; KVKK açısından reCAPTCHA'ya göre daha uygun) ve honeypot alanı.
- [ ] CSRF: durum değiştiren her istek için senkronize token (form gizli alanı ya da `X-CSRF-Token` başlığı), ek olarak `SameSite=Lax` ve `Origin` kontrolü.
- [ ] Denetim kaydı: giriş, başarısız giriş, rol değişikliği, 2FA açma/kapama, parola değişikliği.

**Kabul kriterleri**
- Her korumalı uç nokta için "yetkisiz → 401/403" ve "başka yazarın yazısı → 403/404" testleri var.
- Bilinmeyen ve bilinen e-postayla giriş/sıfırlama yanıtları içerik ve süre bakımından ayırt edilemiyor (testle).
- Parola değişikliğinden sonra eski oturum çerezi 401 alıyor (testle).
- 2FA'sı olmayan personel paneli açamıyor; 2FA kurulum ekranına yönleniyor.
- Hız sınırları çok süreçli çalışmada (2 worker) da geçerli (testle).

---

### H3 · İçerik modeli ve yayın akışı

**Amaç:** Yazının taslaktan yayına güvenli ve kontrollü bir yolculuğu; öne çıkarma, zamanlama ve geri alma.

- [ ] `posts`, `categories`, `tags`, `post_revisions`, `slug_redirects`, `post_sources`, `pages`, `site_settings` tabloları (bölüm 3).
- [ ] Durum makinesi, geçişler tek bir serviste ve testli:
  `draft → in_review → published`, `draft → scheduled → published`, `published → archived`, `published → draft` (yayından kaldır). Yazar yalnızca `in_review`'a gönderebilir; yayınlama yetkisi editörde.
- [ ] Zamanlanmış yayın: arka plan işçisi dakikada bir `scheduled_at <= now()` yazıları yayınlar. Saat dilimi `Europe/Istanbul` olarak gösterilir, UTC saklanır.
- [ ] Öne çıkarma: `is_featured` + `featured_rank`; ana sayfada 1 büyük + 2–4 ikincil yuva. Panelde sürükle-bırak ile sıralama.
- [ ] Sabitleme: kategori sayfasında en üste sabitlenen yazı (isteğe bağlı).
- [ ] Revizyonlar: her kayıtta sürüm; panelde iki sürümü karşılaştırma ve geri yükleme.
- [ ] Slug değişince eski slug `slug_redirects`'e yazılır ve 301 ile yönlenir.
- [ ] İçerik hattı: Tiptap JSON → sunucuda HTML'e çevirme → `nh3` ile izin listesine göre temizleme → `content_html`. İzin listesi açıkça tanımlı (başlıklar, paragraf, liste, alıntı, bağlantı, görsel, figür, kod, tablo, özel kutucuk). Dış bağlantılara `rel="noopener noreferrer"`. Okuma süresi ve içindekiler tablosu bu aşamada hesaplanır.
- [ ] Türkçe tam metin arama: `search_vector = setweight(başlık, A) || setweight(özet, B) || setweight(içerik, C)`, `turkish` + `unaccent` yapılandırmasıyla, GIN indeksi. Yazım hatalarına karşı `pg_trgm` ile başlık benzerliği.
- [ ] YMYL alanları: `reviewer_id` ve `reviewed_at` (uzman onayı), kaynakça, "son güncelleme" tarihi.
- [ ] Silme yumuşak olsun (`deleted_at`); kalıcı silme yalnızca admin'de ve onaylı.
- [ ] Herkese açık uç noktalar yalnızca `published` ve `published_at <= now()` yazıları görür; bu kural tek bir sorgu yardımcısında, her yerde aynı.

**Kabul kriterleri**
- Taslak, zamanlanmış ve arşivlenmiş yazılar herkese açık sayfalarda, aramada, sitemap'te, RSS'te ve API'de görünmüyor (her biri için test).
- `<script>`, `onerror=`, `javascript:` bağlantısı, `style` içinde `expression` gibi zararlı içerik `content_html`'e ulaşmıyor (test listesi OWASP XSS örneklerinden).
- "kaygi", "KAYGI" ve "kaygılar" aramaları "Kaygı ve Uyku İlişkisi" yazısını buluyor.
- Zamanlanan bir yazı belirlenen dakikada kendiliğinden yayına giriyor (testle; saat taklit edilerek).
- Slug değiştirilen yazının eski URL'si 301 döndürüyor.

---

### H4 · Medya yönetimi

**Amaç:** Yazarın görselleri güvenle yükleyip yeniden kullanabilmesi; okura hızlı ve doğru boyutta görsel sunmak.

- [ ] Yükleme uç noktası: en fazla 10 MB; içerik türü dosya imzasından (magic bytes) belirlenir, uzantıya güvenilmez. İzinli türler: JPEG, PNG, WebP, GIF (animasyonsuz kare alınır). SVG reddedilir.
- [ ] Pillow ile açılıp yeniden kodlanır: EXIF/GPS ve tüm meta veri silinir, renk profili sRGB'ye çevrilir, piksel sayısı sınırlanır (decompression bomb koruması).
- [ ] Varyantlar: 480, 960, 1600 px genişlikte WebP + orijinal oranında JPEG yedeği. İşçide asenkron üretilir; hazır olana kadar panelde "işleniyor".
- [ ] Depolama soyutlaması: `LocalStorage` (geliştirme) ve `S3Storage` (üretim). Dosya adları rastgele; kullanıcı dosya adı kullanılmaz. Medya ayrı bir yoldan (`/media/...`) ve `Content-Disposition`/`nosniff` başlıklarıyla sunulur.
- [ ] Medya kütüphanesi: ızgara görünüm, arama, filtre (yükleyen, tarih, kullanılmayanlar), alt metin/altyazı/kaynak düzenleme, odak noktası seçimi (kırpmalar bu noktaya göre).
- [ ] Alt metin, yayın kontrol listesinde zorunlu.
- [ ] Kullanımda olan medya silinemez; önce hangi yazılarda geçtiği gösterilir.
- [ ] Kullanıcı avatarları: kare kırpma, 256 px, aynı güvenlik hattı.
- [ ] Kapak görseli olmayan yazılar mevcut kategori illüstrasyonunu kullanmaya devam eder; Open Graph için illüstrasyon + başlıktan otomatik 1200×630 PNG üretilir.

**Kabul kriterleri**
- `.jpg` uzantılı bir HTML/SVG dosyası, EXIF'li bir fotoğraf ve 20.000×20.000 piksellik bir PNG ile yapılan testler: ilki reddediliyor, ikincisinin çıktısında EXIF yok, üçüncüsü reddediliyor.
- Yazı sayfasındaki görseller `srcset`/`sizes`, `width`/`height` ve `loading="lazy"` ile geliyor (LCP görseli hariç; o `fetchpriority="high"`).

---

### H5 · Yönetim paneli ve editör deneyimi

**Amaç:** Teknik olmayan bir yazarın yazı ve görselleri istediği gibi düzenleyip, yayından önce kontrol edip, güvenle yayınlayabilmesi.

**Panel iskeleti**
- [ ] `/panel` altında SPA (K7). Türkçe arayüz, mevcut çizgi roman temasının sadeleştirilmiş hâli. Mobilde de kullanılabilir.
- [ ] Gösterge paneli: taslaklar, incelemedekiler, zamanlananlar, son yorumlar (onay bekleyen sayısı), son 30 günün en çok okunanları.
- [ ] Yazı listesi: durum, kategori, yazar filtreleri; arama; toplu işlem (arşivle, kategori değiştir).

**Editör**
- [ ] Tiptap ile blok tabanlı editör: başlıklar (H2–H4), kalın/italik/altı çizili, bağlantı, madde ve numaralı liste, alıntı, ayraç, tablo, kod.
- [ ] Görsel bloğu: medya kütüphanesinden seçme ya da sürükle-bırak/yapıştır ile yükleme; **hizalama** (sola, ortaya, sağa, tam genişlik), **boyut** (küçük, orta, büyük, tam), **altyazı** ve **kaynak**, alt metin. İki ya da üç görsellik galeri bloğu.
- [ ] Özel bloklar: "Bilgi kutusu", "Uyarı" (ör. "Bu yazı tıbbi tavsiye değildir"), "Alıştırma" (adım adım egzersiz), "Öne çıkan alıntı", YouTube gömme (yalnızca `youtube-nocookie.com`, tıklanınca yüklenir).
- [ ] Otomatik kayıt (birkaç saniye hareketsizlikte), "kaydedildi" göstergesi, sayfadan ayrılırken kaydedilmemiş değişiklik uyarısı. İki kişi aynı yazıyı açarsa uyarı (iyimser kilit: `updated_at` sürüm kontrolü).
- [ ] Yan panel: kategori, etiketler (otomatik tamamlama), kapak görseli, özet, slug, yazar, uzman onaylayan, kaynakça, yorumlara açık/kapalı, öne çıkar.
- [ ] SEO paneli: meta başlık/açıklama (karakter sayacı), Google sonuç önizlemesi, sosyal medya kart önizlemesi, canonical, `noindex`.
- [ ] **Önizleme:** yazı, herkese açık sitedeki görünümüyle (masaüstü ve mobil genişlikte) açılır. Paylaşılabilir önizleme bağlantısı: imzalı, süreli, `noindex`.
- [ ] **Yayın kontrol listesi** (yayınla butonundan önce): başlık var, özet 50–160 karakter, kategori seçili, kapak ya da illüstrasyon, tüm görsellerde alt metin, kırık iç bağlantı yok, en az bir H2, meta açıklama dolu, kaynakça (uyarı düzeyinde). Eksikler tıklanınca ilgili alana gider.
- [ ] Yayınla / zamanla / incelemeye gönder / yayından kaldır; her eylem denetim kaydına.
- [ ] Revizyon geçmişi: sürümleri listele, farkı göster, geri yükle.

**Diğer ekranlar**
- [ ] Öne çıkanlar: ana sayfa yuvalarını sürükle-bırak ile düzenleme.
- [ ] Yorum moderasyonu: onay bekleyenler, şikâyet edilenler; onayla/reddet/spam; kullanıcıyı askıya al. Klavye kısayollarıyla hızlı moderasyon.
- [ ] Kategori ve etiket yönetimi (renk ve illüstrasyon seçimi dahil); sabit sayfalar; site ayarları (başlık, sosyal hesaplar, duyuru bandı, menü bağlantıları).
- [ ] Kullanıcılar: arama, rol değiştirme, askıya alma, 2FA sıfırlama (admin, denetim kaydıyla).
- [ ] Denetim kaydı görüntüleyici (yalnızca admin).

**Kabul kriterleri**
- Test senaryosu, panelin hiç anlatılmadığı biri tarafından tamamlanabiliyor: "İki görselli (biri sola hizalı, biri tam genişlik, ikisi de altyazılı) bir yazı yaz, önizle, kontrol listesini geçir, yarın 09:00'a zamanla."
- Kontrol listesi eksikken "Yayınla" pasif; eksikler listeleniyor.
- Playwright uçtan uca testleri: yazı oluşturma → önizleme → yayın → herkese açık sayfada görünme; yorum moderasyonu akışı.
- Panel `noindex` ve `robots.txt` ile kapalı; personel olmayan kullanıcı `/panel`'e girdiğinde 403 sayfası görüyor.

---

### H6 · Sunucu tarafı render ve blog arayüzü

**Amaç:** Müşterinin beğendiği kimliği koruyarak siteyi gerçek bir blog gibi okunur, gezilir ve hızlı hâle getirmek.

**Tasarım yönü:** Kalın çizgiler, sert gölgeler, pastel kategori renkleri ve karakterler kalır. Değişen şey hiyerarşi: içerik öne çıkar, dekor geri çekilir. Kartlarda çizgi ve gölge inceltilir; okuma alanında beyaz zemin ve rahat tipografi kullanılır.

**Altyapı**
- [ ] Jinja2 şablonları: `base.html` (header, footer, meta blokları), bileşen makroları (yazı kartı, kategori çipi, sayfalama, yazar kutusu, breadcrumb).
- [ ] Tasarım belirteçleri (`tokens.css`): renk, boşluk, tipografi ölçeği, gölge. Mevcut `style.css` bileşenlere bölünür.
- [ ] Fontlar kendi sunucumuzdan (WOFF2, yalnızca Latin + Türkçe karakter alt kümesi, `font-display: swap`, ana fontta preload).
- [ ] JS ve CSS derlemesi (Vite ya da esbuild): hash'li dosya adları, `Cache-Control: immutable`. GSAP kendi sunucumuzdan; yalnızca gerçekten kullanılan animasyonlar, `prefers-reduced-motion`'a saygı.
- [ ] İsteğe bağlı karanlık mod: sistem tercihine uyar, elle değiştirilebilir.

**Sayfalar**
- [ ] **Header:** logo; kategoriler menüsü (mobilde açılır menü); arama simgesi; giriş yapmamışsa "Giriş yap", yapmışsa avatar menüsü (Hesabım, Kaydettiklerim, personelse Panel, Çıkış).
- [ ] **Ana sayfa:** dev hero küçülür ve kısa bir karşılama bandına dönüşür. Altında: büyük öne çıkan yazı + 2–4 ikincil öne çıkan; "Son yazılar" listesi (sayfalamalı); yan sütunda (mobilde altta) "En çok okunanlar", kategoriler, bülten kutusu; kategori şeridi; alt kısımda kısa "Hakkında".
- [ ] **Yazı sayfası:** breadcrumb; kategori çipi; başlık; yazar (avatar, unvan) + "Uzman onaylı" rozeti; yayın ve güncelleme tarihi; okuma süresi; kapak (yükseklik sınırlı, illüstrasyon küçültülmüş); 65–72 karakterlik satır genişliği ve 18–20 px gövde metni; içindekiler (uzun yazılarda; masaüstünde yapışkan yan sütun, mobilde katlanır); okuma ilerleme çubuğu; özel blokların stilleri; kaynakça; etiketler; beğeni ve kaydet butonları; paylaşım (WhatsApp, X, LinkedIn, bağlantı kopyala; izleyici betik yok, düz bağlantılar); yazar kutusu; önceki/sonraki yazı; benzer yazılar; yorumlar; sağlık uyarısı ve kriz yönlendirmesi ("Acil durumda 112'yi arayın", bir uzmana başvuru önerisi).
- [ ] **Kategori, etiket, yazar sayfaları:** başlık, açıklama, illüstrasyon ya da avatar, yazı listesi, sayfalama.
- [ ] **Arama sayfası:** sonuç sayısı, vurgulu eşleşmeler (`ts_headline`), boş sonuçta öneriler.
- [ ] **Arşiv sayfası:** yıllara ve aylara göre.
- [ ] **Hesap sayfaları:** giriş, kayıt, şifre sıfırlama, e-posta doğrulama, hesabım (profil, avatar, parola, oturumlar, kaydettiklerim, verilerimi indir, hesabımı sil).
- [ ] **Hata sayfaları:** 404 (illüstrasyonlu, arama kutusu ve popüler yazılarla), 403, 429, 500.
- [ ] **Footer:** kategoriler, sabit sayfalar, sosyal hesaplar, RSS, bülten, yasal bağlantılar, sağlık uyarısı.
- [ ] Rastgele yazı: sunucuda `/rastgele` yönlendirmesi (100 yazı çekmeden).

**Erişilebilirlik (WCAG 2.1 AA)**
- [ ] Renk kontrastı (özellikle pastel zeminlerde metin), görünür odak, klavyeyle tam gezinme, anlamlı başlık sırası, form etiketleri ve hata mesajları, `aria-live` bildirimleri, mobilde 44 px dokunma hedefleri.

**Kabul kriterleri**
- JavaScript kapalıyken bile tüm herkese açık sayfalar okunabiliyor ve gezilebiliyor (beğeni ve yorum gönderme hariç).
- Lighthouse (mobil, staging): Performans ≥ 90, Erişilebilirlik ≥ 95, En İyi Uygulamalar ≥ 95, SEO = 100. Bu eşikler CI'da Lighthouse CI ile korunuyor.
- Core Web Vitals hedefleri: LCP < 2,5 sn, CLS < 0,1, INP < 200 ms.
- axe ile ciddi ya da kritik erişilebilirlik ihlali yok (Playwright testinde).
- Müşteri yeni tasarımı onayladı (ekran görüntüleri ve staging bağlantısıyla).

---

### H7 · Etkileşim: beğeni, yorum, bülten

**Amaç:** Giriş yapmış okurların yazılarla etkileşime girmesi; bunun spam ve kötüye kullanıma karşı yönetilebilir olması.

**Beğeni ve kaydetme**
- [ ] Giriş yapmış kullanıcı için beğeni aç/kapa; DB kısıtıyla kullanıcı başına bir beğeni; sayaç transaction içinde güncellenir. İyimser arayüz güncellemesi, hata olursa geri alınır.
- [ ] Giriş yapmamış kullanıcı beğeniye tıklayınca giriş sayfasına yönlenir ve döndüğünde aynı yazıya gelir (`next` parametresi, yalnızca site içi yollara izin verilerek; açık yönlendirme açığı olmasın).
- [ ] "Kaydet" (yer imi) ve `/hesabim/kaydettiklerim`.

**Yorumlar**
- [ ] E-postası doğrulanmış kullanıcılar yorum yazabilir; tek seviye yanıt.
- [ ] Gövde düz metin (en fazla 2000 karakter). Satır sonları korunur, bağlantılar otomatik bağlantıya çevrilir ve `rel="nofollow ugc noopener"` alır. HTML kabul edilmez.
- [ ] Moderasyon politikası (H0'da müşteriyle netleşir). Önerilen: ilk 3 yorumu onaylanana kadar yeni kullanıcının yorumları ön moderasyona düşer; sonra otomatik yayınlanır. Bağlantı içeren yorum her zaman moderasyona düşer.
- [ ] Spam koruması: hız sınırı (ör. kullanıcı başına dakikada 2, günde 30), honeypot, Türkçe küfür/hakaret listesiyle işaretleme, tekrarlanan içerik tespiti.
- [ ] Düzenleme 15 dakika içinde (düzenlendi etiketiyle); kullanıcı kendi yorumunu silebilir (yerinde "bu yorum silindi" kalır, yanıtlar korunur).
- [ ] Şikâyet et: nedenle birlikte; belirli sayıda şikâyette yorum otomatik gizlenip moderasyona düşer.
- [ ] Yazı başına "yorumlara kapat" seçeneği.
- [ ] Yorum formunun üstünde kısa bir uyarı: "Kendinle ilgili sağlık bilgisi paylaşırken dikkatli ol; yorumlar herkese açıktır." Psikoloji blogunda okurlar özel nitelikli kişisel veri paylaşabilir; KVKK açısından önemli.
- [ ] Bildirimler (e-posta, kullanıcı tercihine bağlı): yorumuna yanıt geldiğinde; yazar, yazısına yorum geldiğinde. Her e-postada tek tıkla abonelikten çıkma.

**Bülten**
- [ ] Çift onaylı abonelik (onay e-postası), rıza metni sürümü ve zamanı saklanır.
- [ ] Yeni yazı bildirimi ya da haftalık özet (H0'da netleşir); her e-postada abonelikten çıkma bağlantısı ve `List-Unsubscribe` başlığı.
- [ ] Gönderim sağlayıcı üzerinden; SPF, DKIM, DMARC kayıtları (H10).

**Kabul kriterleri**
- Aynı kullanıcının aynı yazıyı eşzamanlı 20 istekle beğenmesi sonunda sayaç 1 (testle).
- Yorumdaki `<img src=x onerror=alert(1)>` metin olarak görünüyor, çalışmıyor (testle).
- Askıya alınan kullanıcı beğeni ve yorum yapamıyor; mevcut oturumları düşüyor.
- Moderasyona düşen yorum yalnızca yazarına ve moderatörlere görünüyor.

---

### H8 · SEO ve keşfedilebilirlik

**Amaç:** Yazıların arama motorlarında ve sosyal medyada doğru, zengin ve güvenilir görünmesi.

**Teknik SEO**
- [ ] Her sayfada benzersiz `<title>` ve `<meta name="description">` (yazıda meta alanı yoksa özetten), `<link rel="canonical">`, `<html lang="tr">`.
- [ ] Open Graph ve Twitter Card etiketleri; yazı başına 1200×630 OG görseli (H4).
- [ ] JSON-LD yapılandırılmış veri: `WebSite` + `SearchAction`, `Organization`, `BlogPosting` (yazar, yayın/güncelleme tarihi, görsel, `reviewedBy`), `BreadcrumbList`, `Person` (yazar sayfası), `CollectionPage` (kategori).
- [ ] `sitemap.xml` (yazılar, kategoriler, etiketler, yazarlar, sabit sayfalar; `lastmod` ile; yazı sayısı artarsa sitemap index). Yeni yazı yayınlanınca önbellek yenilenir.
- [ ] `robots.txt`: `/panel`, `/api`, `/ara`, `/hesabim` kapalı; sitemap adresi bildirilir.
- [ ] RSS/Atom akışı (site geneli ve kategori bazında), `<link rel="alternate">` ile duyurulur.
- [ ] 301 yönlendirmeler: `article.html?id=` → `/yazi/{slug}`; slug değişiklikleri; `www` ↔ çıplak alan adı ve HTTP → HTTPS tek bir kanonik adrese.
- [ ] Sayfalamada `?sayfa=1` kanonik olarak sayfasız adrese; boş/aşırı sayfa numarası 404.
- [ ] Etiket sayfaları en az 2 yazı içermiyorsa `noindex` (ince içerik).
- [ ] Hızlı yanıt için yayınlanmış sayfalarda kısa süreli önbellek (`Cache-Control: public, max-age=60, stale-while-revalidate`), yayın/düzenlemede geçersiz kılma.
- [ ] Görsel SEO: anlamlı dosya adları (slug'dan), alt metinler, `<figure>`/`<figcaption>`.

**İçerik ve güven (YMYL / E-E-A-T)**
- [ ] Yazar sayfaları: unvan, uzmanlık, eğitim, sosyal bağlantılar.
- [ ] "Uzman onaylı" bilgisi ve tarihi; kaynakça; "son güncelleme" tarihi.
- [ ] Hakkında ve İletişim sayfaları; editoryal ilkeler sayfası (içerik nasıl hazırlanıyor, kim onaylıyor, düzeltme politikası).
- [ ] Tüm yazılarda sağlık uyarısı ve kriz yönlendirmesi.
- [ ] İç bağlantı: benzer yazılar, editörde "ilgili yazı bağla" önerisi.

**Ölçüm**
- [ ] Google Search Console ve Bing Webmaster doğrulaması, sitemap gönderimi.
- [ ] Gizlilik dostu analitik (K11) kurulumu.

**Kabul kriterleri**
- Google Zengin Sonuç Testi ve Schema.org doğrulayıcısı yazı, kategori ve yazar sayfalarında hatasız.
- Sosyal önizleme (Facebook Sharing Debugger, LinkedIn Post Inspector) doğru başlık, açıklama ve görsel gösteriyor.
- Taslak ya da `noindex` bir sayfa sitemap'te yok (testle).
- Eski `article.html?id=...` bağlantısı tek adımda 301 ile doğru yazıya gidiyor.

---

### H9 · Güvenlik sertleştirme ve KVKK uyumu

**Amaç:** Yayına çıkmadan önce bilinen bir standarda göre doğrulanmış güvenlik ve yasal uyum. Hedef: **OWASP ASVS 4.0 Seviye 2**.

**Uygulama güvenliği**
- [ ] CSP sıkılaştırılır: `script-src 'self' 'nonce-…'`; `'unsafe-inline'` kaldırılır (stiller dahil); CDN izinleri kalkar; `img-src 'self' <medya alan adı>`; `upgrade-insecure-requests`. İhlal raporları için `report-to` uç noktası.
- [ ] Diğer başlıklar: HSTS (`preload` adayı), `Cross-Origin-Resource-Policy`, `Permissions-Policy` genişletilir. `TrustedHostMiddleware` ile yalnızca beklenen alan adları.
- [ ] İstek gövdesi boyut sınırları (JSON 1 MB, yükleme 10 MB); zaman aşımları.
- [ ] Hata yanıtları iç ayrıntı sızdırmıyor; üretimde `/docs` ve `/redoc` kapalı ya da yalnızca admin'e açık.
- [ ] Gizli anahtarlar yalnızca ortam/secret store'da; repoda yok (CI'da gitleaks taraması). Anahtar döndürme prosedürü belgelenir.
- [ ] TOTP sırları ve diğer hassas alanlar uygulama düzeyinde şifreli (anahtar ortamdan).
- [ ] Günlüklerde parola, token, çerez, tam IP ve e-posta yok (maskeleme filtresi ve testi).
- [ ] Denetim kaydı yalnızca eklenebilir (uygulama DB kullanıcısının `UPDATE`/`DELETE` yetkisi yok).

**Tedarik zinciri ve otomatik tarama (CI)**
- [ ] `pip-audit` ve `npm audit` (yüksek seviyede başarısız), Dependabot, bağımlılık sürümleri kilitli (`uv.lock` ya da `pip-tools` ile hash'li `requirements.txt`, `package-lock.json`).
- [ ] Statik analiz: Ruff `S` (bandit) kuralları, CodeQL (Python + JS).
- [ ] Konteyner taraması: Trivy (yüksek/kritik açıkta başarısız); imaj sürümleri sabit, root olmayan kullanıcı (mevcut).
- [ ] OWASP ZAP baseline taraması staging'e karşı.

**Manuel doğrulama**
- [ ] ASVS L2 kontrol listesi madde madde doldurulur (`docs/security/asvs.md`); her maddenin karşılığı (kod, test, ayar) yazılır.
- [ ] Tehdit modeli (`docs/security/threat-model.md`): varlıklar, aktörler, güven sınırları, STRIDE tablosu.
- [ ] Elle sızma testi turu: yetki atlatma (IDOR), CSRF, XSS (yorum, profil, yazı), açık yönlendirme, dosya yükleme, hız sınırı atlatma, oturum yönetimi.
- [ ] `/.well-known/security.txt` (RFC 9116) ve sorumlu bildirim politikası.

**KVKK ve yasal metinler** (metinler müşterinin hukuk danışmanınca onaylanmalı; biz taslak ve teknik altyapıyı sağlarız)
- [ ] Kişisel veri envanteri: hangi veri, hangi amaçla, ne kadar süre, kimle paylaşılıyor (e-posta sağlayıcısı, barındırma, depolama). Yurt dışı aktarımı varsa ayrıca değerlendirilmeli.
- [ ] Aydınlatma metni, gizlilik politikası, çerez politikası, kullanım koşulları, yorum kuralları sayfaları.
- [ ] Çerezler: yalnızca zorunlu çerezler (oturum, CSRF) kullanılır, analitik çerezsizdir; bu durumda onay bandı gerekmez. İleride zorunlu olmayan çerez eklenirse açık rıza bandı şart.
- [ ] Kayıt ve bülten formlarında aydınlatma bağlantısı; bülten için ayrı açık rıza kutusu (varsayılan işaretsiz).
- [ ] Kullanıcı hakları: "Verilerimi indir" (JSON), "Hesabımı sil" (anonimleştirme; yorumlar "silinmiş kullanıcı" olarak kalır ya da kullanıcı tercihine göre silinir).
- [ ] Saklama süreleri ve otomatik temizlik: süresi dolmuş oturumlar ve token'lar, eski IP hash'leri, onaylanmamış kayıtlar (ör. 7 gün), reddedilmiş yorumlar.

**Kabul kriterleri**
- Mozilla Observatory A+, securityheaders.com A+, SSL Labs A+ (üretim alan adında).
- ZAP baseline taramasında yüksek ya da orta seviyede bulgu yok; düşük seviyeli bulgular gerekçesiyle kayıtlı.
- `pip-audit`, `npm audit`, Trivy ve CodeQL temiz ya da her istisna gerekçeli ve süreli.
- ASVS L2 listesinde "uygulanmadı" maddesi kalmadı ya da her biri müşteriyle konuşulup kabul edildi.
- Yasal metinler yayında ve footer'dan erişilebilir.

---

### H10 · Operasyon ve yayına alma

**Amaç:** Sitenin üretimde güvenilir çalışması; bir sorun olduğunda fark edilip hızla geri dönülebilmesi.

- [ ] Üretim ortamı (K12): Caddy ile otomatik TLS, HTTP/2–3, gzip/zstd sıkıştırma; statik ve medya için uzun önbellek.
- [ ] Staging ortamı: üretimle aynı yapı, ayrı DB, `noindex` ve parola korumalı.
- [ ] CI/CD: `main`'e birleşince staging'e otomatik deploy; üretime etiketle (`v*`) ve onayla deploy. Göçler deploy'dan önce ayrı adımda; geriye uyumlu göç kuralı (önce ekle, sonra kullan, en son kaldır).
- [ ] Sağlık uç noktaları: `/healthz` (canlılık), `/readyz` (DB ve Redis erişimi).
- [ ] Yedekleme: günlük şifreli `pg_dump` + haftalık tam yedek, site dışı depolamada, 30 gün saklama. Medya deposu için sürümleme ya da yedekleme. **Geri yükleme provası** yapılır ve süresi kaydedilir.
- [ ] İzleme: hata takibi (Sentry ya da kendi sunucumuzda GlitchTip; kişisel veri temizlemesi açık), uptime izleme (dakikalık), yapılandırılmış JSON günlükler, disk/CPU/bellek uyarıları, sertifika süresi uyarısı.
- [ ] E-posta DNS kayıtları: SPF, DKIM, DMARC (`p=quarantine` ile başlayıp `reject`'e).
- [ ] Mevcut içeriğin üretime taşınması; eski URL yönlendirmelerinin doğrulanması.
- [ ] `docs/runbook.md`: deploy, geri alma, yedekten dönüş, anahtar döndürme, olay müdahalesi (hesap ele geçirme, spam saldırısı, site çökmesi).
- [ ] Yayın öncesi kontrol listesi (`docs/launch-checklist.md`) ve yayın günü takibi.

**Kabul kriterleri**
- Yedekten boş bir sunucuya geri yükleme provası belgelenmiş ve 1 saatin altında.
- Bilerek kırılan bir deploy, belgelenen adımlarla 10 dakikanın altında geri alınabiliyor.
- Uptime izleyicisi ve hata takibi, test amaçlı oluşturulan bir hatada bildirim gönderiyor.
- Yük testi üretime benzer staging'de: 100 eşzamanlı kullanıcıda p95 yanıt süresi < 300 ms, hata oranı %0.

---

### H11 · Teslim ve sonrası

**Amaç:** Müşterinin siteyi bize bağımlı olmadan kullanabilmesi ve bakımın sürdürülebilir olması.

- [ ] Türkçe kullanım kılavuzu (`docs/kullanim-kilavuzu.md`, ekran görüntüleriyle): yazı yazma, görsel ekleme, önizleme, zamanlama, öne çıkarma, yorum moderasyonu, kullanıcı yönetimi, 2FA kurulumu.
- [ ] Müşteriyle canlı bir eğitim oturumu; sık sorulanlar listesi.
- [ ] Tüm hesapların (alan adı, barındırma, e-posta, depolama, Search Console) sahipliğinin müşteride olduğunun ve erişim bilgilerinin güvenli biçimde teslim edildiğinin doğrulanması.
- [ ] README'nin yeni mimariye göre güncellenmesi; mimari karar kayıtları (`docs/adr/`).
- [ ] Bakım planı önerisi: aylık bağımlılık güncellemesi, yedek kontrolü, güvenlik taraması, Search Console incelemesi.
- [ ] Sonraki adımlar listesi (bölüm 9'dan).

**Kabul kriterleri**
- Müşteri kılavuzla tek başına bir yazıyı baştan sona yayınlayabildi.
- Teslim tutanağı (hangi hesaplar, hangi anahtarlar, kimde) imzalandı.

---

## 6. Hedefler arası bağımlılıklar

```mermaid
flowchart TD
    H0[H0 Kararlar] --> H1[H1 Veritabanı ve altyapı]
    H1 --> H2[H2 Kimlik ve yetki]
    H1 --> H3[H3 İçerik modeli]
    H3 --> H4[H4 Medya]
    H2 --> H5[H5 Yönetim paneli]
    H3 --> H5
    H4 --> H5
    H3 --> H6[H6 SSR ve blog arayüzü]
    H2 --> H7[H7 Beğeni, yorum, bülten]
    H6 --> H7
    H6 --> H8[H8 SEO]
    H5 --> H9[H9 Güvenlik ve KVKK]
    H7 --> H9
    H8 --> H9
    H9 --> H10[H10 Yayına alma]
    H10 --> H11[H11 Teslim]
```

- H2 ve H3 birbirinden bağımsızdır, H1'den sonra paralel ilerleyebilir.
- H6'nın tasarım çalışması (taslaklar, müşteri onayı) H0'dan hemen sonra başlayabilir; şablonlara dökülmesi H3'ü bekler.
- H9'daki otomatik taramalar (pip-audit, CodeQL, gitleaks, Trivy) H1'de CI'a eklenir ve her hedefte çalışır. H9 yalnızca son doğrulama ve eksiklerin kapatılmasıdır, güvenlik en sona bırakılmaz.

---

## 7. Müşteriye sorulacaklar

1. **Alan adı:** `psikopediblog.com` mu (mevcut sayfadaki e-posta adresinden), başka bir alan adı mı? Kimin adına kayıtlı?
2. **Barındırma bütçesi:** aylık ne kadar? (VPS + Docker Compose en ekonomik ve esnek seçenek; yönetilen PaaS + yönetilen Postgres daha az bakım ister ama daha pahalı.)
3. **Yazarlar:** kaç kişi yazacak? Uzman (psikolog) onayı süreci olacak mı, onaylayan kim?
4. **Okur hesapları:** e-posta + parola yeterli mi, Google ile giriş de istenir mi?
5. **Yorum politikası:** tüm yorumlar ön onaylı mı, yukarıdaki "ilk 3 yorum onaylı, sonra otomatik" önerisi mi?
6. **Bülten:** istenir mi? Yeni yazı bildirimi mi, haftalık özet mi?
7. **Analitik:** çerezsiz, kendi sunucumuzda bir analitik yeterli mi? Google Analytics şart mı? (Şartsa çerez onay bandı gerekir.)
8. **Tasarım:** karakter çizimleri ve renkler aynen kalsın mı? Karanlık mod istenir mi? Logo değişecek mi?
9. **İçerik:** mevcut 8 örnek yazı kalacak mı? Taşınacak başka bir kaynak var mı (eski blog, Word dosyaları)?
10. **Yasal:** KVKK metinlerini kontrol edecek bir hukuk danışmanı var mı? Site bir şirket mi, şahıs mı adına?
11. **Sosyal medya:** hangi hesaplar footer'da ve yazar profillerinde gösterilecek?
12. **Gelecek:** reklam, ücretli içerik ya da randevu alma gibi bir plan var mı? (Şimdi kapsam dışı ama mimariyi etkileyebilir.)

---

## 8. Riskler

| Risk | Etki | Önlem |
|---|---|---|
| Kapsam büyümesi (her hedefe "bir şey daha") | Teslim gecikir | Hedeflerin kabul kriterleri sabit; yeni istekler bölüm 9'a yazılır ve ayrıca konuşulur. |
| Yorumlarda kriz içerikli ya da özel nitelikli veri paylaşımı | Hukuki risk, okurun zarar görmesi | Uyarı metni, moderasyon, kriz yönlendirmesi, şikâyet akışı, yorum kuralları. |
| Spam ve bot kayıtları | Moderasyon yükü, itibar | E-posta doğrulama, bot koruması, hız sınırı, ön moderasyon. |
| Tek sunucu, tek arıza noktası | Kesinti | Günlük yedek, provası yapılmış geri yükleme, uptime uyarısı. Ölçek gerektirirse yönetilen Postgres'e geçiş kolay (yalnızca `DATABASE_URL`). |
| Personel hesabının ele geçirilmesi | İçerik tahrifatı | Zorunlu 2FA, denetim kaydı, revizyonlardan geri alma, oturum iptali. |
| Editörün (Tiptap) ürettiği içeriğin uzun vadede biçim değiştirmesi | Eski yazıların bozulması | JSON şeması sürümlü; HTML sunucuda yeniden üretilebilir (`reindex` komutu). |
| Müşteri hesap ve anahtarlarının bizde kalması | Bağımlılık, güven sorunu | Tüm hesaplar baştan müşteri adına (H0), teslim tutanağı (H11). |

---

## 9. Kapsam dışı (şimdilik)

Bunlar istenirse ayrı hedef olarak eklenir; mimari bunları engellemez.

- Çok dilli içerik
- Ücretli üyelik, bağış, reklam yönetimi
- Randevu alma, danışan paneli (sağlık verisi işleneceği için ayrıca hukuki değerlendirme gerekir)
- Mobil uygulama, push bildirimleri
- Gerçek zamanlı ortak düzenleme (iki yazar aynı anda)
- Podcast/video barındırma
- Yazar başına gelir paylaşımı ya da yazar başvurusu akışı

---

## 10. Çalışma kuralları

- Her değişiklik bir dalda ve PR ile; `main` her an deploy edilebilir.
- Her PR: testler (yeni davranış için yeni test), Ruff, tip kontrolü (mypy/pyright, H1'de eklenir), CI yeşil.
- Güvenlikle ilgili her uç nokta için yetkisiz erişim testi zorunlu.
- Göçler geriye uyumlu; veri kaybettiren göç ayrıca onaylanır.
- Gizli bilgi repoya girmez; `.env.example` güncel tutulur.
- Arayüz metinleri Türkçe ve tutarlı (ses tonu: samimi, "sen" dili; mevcut sitedeki gibi).
- Her hedef kapanırken bu dosyadaki kutucuklar işaretlenir ve README güncellenir.
