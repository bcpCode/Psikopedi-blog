# Psikopedi: Gerçek Bir Blog Platformuna Dönüşüm Planı

Bu plan zamana değil hedeflere göre yazıldı. Her hedefin amacı, yapılacakları ve "bitti" sayılması için kabul kriterleri var. Bir hedef ancak kabul kriterlerinin hepsi sağlandığında kapanır. Sıralama bağımlılıklara göre; bağımsız olanlar paralel ilerleyebilir.

**Müşterinin istekleri, kısaca:**

1. Mevcut UI beğenildi; kimliği korunacak ama site daha çok "blog" gibi görünmeli.
2. Arka planda güvenlik öncelikli.
3. Yazar yazılarını rahatça hazırlayıp kontrol edip yayınlayabilmeli; metin ve resimleri istediği gibi düzenleyebilmeli.
4. Yazılar öne çıkarılabilmeli.
5. Okurlar beğenebilmeli ve yorum yazabilmeli.
6. Veritabanı gerçek, güvenli ve kullanışlı olmalı.
7. SEO ve profesyonel bir blogda olması gereken her şey.

**Kapsam kararı:** Okur hesabı olmayacak. Giriş yalnızca site ekibi (yazar, editör, yönetici) için var. Okurlar beğeniyi ve yorumu hesap açmadan yapar; yorumlar yayından önce onaylanır. Böylece sitenin sakladığı kişisel veri en aza iner (bkz. [H7](#h7--etkileşim-beğeni-ve-yorum) ve [H9](#h9--güvenlik-sertleştirme-ve-gizlilik)).

---

## İçindekiler

- [1. Mevcut durum](#1-mevcut-durum)
- [2. Hedef mimari ve temel kararlar](#2-hedef-mimari-ve-temel-kararlar)
- [3. Veri modeli](#3-veri-modeli)
- [4. URL yapısı](#4-url-yapısı)
- [5. Hedefler](#5-hedefler)
  - [H0 · Kararlar ve çalışma düzeni](#h0--kararlar-ve-çalışma-düzeni)
  - [H1 · Gerçek veritabanı ve altyapı temeli](#h1--gerçek-veritabanı-ve-altyapı-temeli)
  - [H2 · Ekip hesapları, kimlik doğrulama ve yetki](#h2--ekip-hesapları-kimlik-doğrulama-ve-yetki)
  - [H3 · İçerik modeli ve yayın akışı](#h3--içerik-modeli-ve-yayın-akışı)
  - [H4 · Medya yönetimi](#h4--medya-yönetimi)
  - [H5 · Yönetim paneli ve editör deneyimi](#h5--yönetim-paneli-ve-editör-deneyimi)
  - [H6 · Sunucu tarafı render ve blog arayüzü](#h6--sunucu-tarafı-render-ve-blog-arayüzü)
  - [H7 · Etkileşim: beğeni ve yorum](#h7--etkileşim-beğeni-ve-yorum)
  - [H8 · SEO ve keşfedilebilirlik](#h8--seo-ve-keşfedilebilirlik)
  - [H9 · Güvenlik sertleştirme ve gizlilik](#h9--güvenlik-sertleştirme-ve-gizlilik)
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
| Güvenlik / performans / gizlilik | GSAP, DOMPurify ve Google Fonts üçüncü taraf CDN'lerden geliyor. Ziyaretçi IP'si üçüncü taraflara gidiyor ve CSP'de dış kaynak izinleri gerekiyor. | `index.html`, `headers.py` |
| Veri | Varsayılan SQLite ve elle yazılmış "eksik kolonu ekle" göçü var; Alembic yok. Render ücretsiz planda disk her deploy'da siliniyor. | `database.py`, `render.yaml` |
| Arama | `ILIKE '%q%'` her sorguda tüm içeriği tarıyor. SQLite'ta Türkçe büyük/küçük harf eşleşmesi bozuk (`İ`/`i`, `I`/`ı`). | `repository.list_articles` |
| Görseller | `image_url` herhangi bir dış URL, `http://` dahil (karışık içerik). Yükleme, boyutlandırma, alt metin yok. | `schemas.py` |
| Kullanılabilirlik | Ana sayfada sayfalama yok (12 yazı sınırı). "Rastgele yazı" 100 yazı çekip içinden seçiyor. 404/500 sayfası yok. | `home.js` |
| Blog hissi | Ana sayfa bir tanıtım sayfası gibi: kategori kartları üstte, ardından ekranı kaplayan bir hero. Yazı sayfasında kapak illüstrasyonu ekranın tamamını alıyor; yazar kutusu, içindekiler, paylaşım, yorum yok. | `index.html`, `style.css` |
| Güven | Yazar bilgisi ve "son güncelleme" tarihi yok; gizlilik sayfası yok. | genel, footer |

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
| K3 | **PostgreSQL 17.** Göçler Alembic ile, sürücü psycopg 3. | Eşzamanlı yazma (yorum, beğeni), JSONB, Türkçe tam metin arama (`turkish` yapılandırması), ICU `tr-TR` sıralama, satır kilitleme, olgun yedekleme araçları. | SQLite: tek yazar için iyiydi; yorum ve beğeniyle eşzamanlı yazma artar. |
| K4 | **Ekip girişi JWT yerine sunucu tarafı oturumla yönetilir.** `__Host-` önekli, `HttpOnly`, `Secure`, `SameSite=Lax` çerez; oturum DB'de saklanır (token'ın yalnızca hash'i). Okurlar için hesap ve oturum yoktur. | Oturum anında iptal edilebilir ("tüm cihazlardan çık", şifre değişince düşür). Token JavaScript'e görünmez, XSS ile çalınamaz. | localStorage'da JWT: XSS ile çalınabilir ve iptal edilemez. |
| K5 | **Parola hash'i Argon2id** (`argon2-cffi`). Eski bcrypt hash'leri girişte otomatik yükseltilir. | OWASP'ın bugünkü ilk önerisi. | bcrypt kalabilir ama 72 bayt sınırı ve düşük bellek maliyeti var. |
| K6 | **Editör: Tiptap (ProseMirror).** İçerik iki biçimde saklanır: düzenleme için JSON (`content_json`), gösterim için sunucuda üretilip `nh3` ile temizlenmiş HTML (`content_html`). | Görsel hizalama/boyut/altyazı, alıntı, kutucuk ("Not", "Uyarı") gibi özel bloklar eklenebilir. Ham HTML yapıştırma riskini ortadan kaldırır. | Markdown: yazar teknik değilse zor. Quill: özel blok desteği zayıf. |
| K7 | **Yönetim paneli ayrı bir SPA** (`/panel`): Vite + TypeScript + React + Tiptap. Aynı origin'den servis edilir, aynı çerez oturumunu kullanır. CORS gerekmez. | Zengin editör, sürükle-bırak, otomatik kayıt gibi etkileşimler SSR ile zahmetli. Tiptap'in en olgun entegrasyonu React. Herkese açık siteye React yüklenmez. | Hazır headless CMS (Strapi, Directus, Payload): ikinci bir sistem, ikinci bir veritabanı şeması ve güvenlik yüzeyi. |
| K8 | **Redis**: hız sınırı, kısa süreli önbellek ve `arq` iş kuyruğu (e-posta, görsel işleme, zamanlanmış yayın). Hız sınırı için IP adresleri yalnızca Redis'te ve birkaç saatlik ömürle tutulur, veritabanına yazılmaz. | Hız sınırını süreçler arası ortak yapar; uzun işleri istekten ayırır. | Postgres tabanlı kuyruk: bir servis eksik olurdu ama hız sınırı için yine ortak bir depo gerekir. |
| K9 | **Görseller sunucuda işlenir**: Pillow ile yeniden kodlanır (EXIF/GPS silinir), WebP varyantları (480/960/1600 px) üretilir, `srcset` ile sunulur. SVG yüklemesi kabul edilmez. Depolama S3 uyumlu (Cloudflare R2 vb.) ya da kalıcı disk. | Güvenlik (polyglot dosyalar, konum sızıntısı) ve performans (LCP). | Dış URL ile görsel: kırık bağlantılar, karışık içerik, kontrol yok. |
| K10 | **Üçüncü taraf CDN kaldırılır.** Fontlar ve JS kendi sunucumuzdan, hash'li dosya adlarıyla ve uzun önbellekle servis edilir. | Gizlilik (ziyaretçi IP'si üçüncü taraflara gitmez), performans, sıkı CSP. | Google Fonts: Avrupa'da IP aktarımı gerekçesiyle dava konusu oldu. |
| K11 | **Gizlilik dostu analitik** (kendi sunucumuzda Umami ya da Plausible, çerezsiz). Görüntülenme sayısı sunucuda tutulur; tekilleştirme Redis'te, her gün değişen tuzla alınmış hash'lerle yapılır ve gün sonunda silinir. Veritabanına yalnızca günlük toplam yazılır. | Çerez onayı gerektirmez, kişisel veri biriktirmez. | Google Analytics: çerez onayı ve yurt dışı aktarımı gerektirir. |
| K12 | **Barındırma:** Docker Compose ile tek bir VPS (app, worker, postgres, redis, caddy) ya da yönetilen Postgres ile bir PaaS. Render ücretsiz planı **üretimde kullanılmaz.** | Ücretsiz planda disk siliniyor ve uygulama uykuya geçiyor. | Kesin seçim müşterinin bütçesine göre H0'da yapılır. |

---

## 3. Veri modeli

PostgreSQL üzerinde, tüm değişiklikler Alembic göçüyle. Zaman damgaları `timestamptz` (UTC), metin aramaları için `citext` ve `unaccent` eklentileri.

```mermaid
erDiagram
    users ||--o{ sessions : "oturum"
    users ||--o{ email_tokens : "davet/sıfırlama"
    users ||--o| author_profiles : "yazar ise"
    users ||--o{ posts : "yazar"
    users ||--o{ comments : "moderasyon"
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
    users ||--o{ audit_log : "eylem"
```

| Tablo | Önemli alanlar | Notlar |
|---|---|---|
| `users` | `email` (citext, benzersiz), `password_hash`, `display_name`, `username` (benzersiz), `role` (`author` · `editor` · `admin`), `status` (`invited` · `active` · `suspended`), `totp_secret_enc`, `totp_pending_enc`, `totp_last_counter`, `password_changed_at`, `last_login_at` | Yalnızca site ekibi. Okur hesabı yok. `avatar_media_id` H4'te. |
| `sessions` | `token_hash` (SHA-256), `user_id`, `mfa_verified`, `remember`, `created_at`, `expires_at`, `last_seen_at`, `user_agent`, `revoked_at` | Token'ın kendisi saklanmaz. |
| `recovery_codes` | `user_id`, `code_hash`, `used_at` | 2FA kurtarma kodları, tek kullanımlık. |
| `email_tokens` | `purpose` (`invite` · `reset`), `token_hash`, `expires_at`, `used_at` | Tek kullanımlık, kısa ömürlü. |
| `author_profiles` | `user_id`, `bio`, `social_links` (JSONB) | `/yazar/{username}` sayfası. |
| `categories` | `slug`, `name`, `description`, `color`, `illustration_key`, `sort_order`, `meta_title`, `meta_description` | Paneldeki yönetim ekranından düzenlenir; mevcut 5 kategori ve çizimleri taşınır. |
| `tags`, `post_tags` | `slug`, `name` | Çoka çok ilişki. |
| `posts` | `slug`, `title`, `excerpt`, `content_json` (JSONB), `content_html`, `content_text`, `toc`, `version` (iyimser kilit), `status` (`draft` · `in_review` · `scheduled` · `published` · `archived`), `published_at`, `scheduled_at`, `author_id`, `category_id`, `cover_media_id`, `is_featured`, `featured_rank`, `allow_comments`, `meta_title`, `meta_description`, `canonical_url`, `og_media_id`, `noindex`, `reading_minutes`, `like_count`, `comment_count`, `view_count`, `search_vector` (tsvector, GIN indeksli), `deleted_at` | Sayaçlar denormalize, tetikleyici ya da transaction içinde güncellenir. Kısmi indeks: `WHERE status = 'published'`. |
| `post_revisions` | `post_id`, `editor_id`, `title`, `content_json`, `created_at` | Her kayıtta (otomatik kayıt dahil, birleştirerek) sürüm; geri alma. |
| `post_sources` | `post_id`, `position`, `citation`, `url` | İsteğe bağlı kaynakça ("Okuduklarım"); yazar isterse doldurur. |
| `slug_redirects` | `old_slug` (benzersiz), `post_id` | Slug değişince eski URL 301 ile yönlenir. |
| `media` | `id` (UUID), `kind` (`image` · `avatar`), `uploader_id`, `name`, `original_filename`, `width`, `height`, `bytes`, `sha256`, `has_alpha`, `alt`, `caption`, `credit`, `focal_x`, `focal_y`, `variants` (JSONB: her dosyanın anahtarı, boyutu, türü) | Aynı dosya iki kez yüklenmez (`kind` + `sha256` benzersiz). |
| `likes` | birincil anahtar (`post_id`, `visitor_hash`), `created_at` | `visitor_hash`: tarayıcıda üretilen rastgele bir kimliğin SHA-256'sı. Kişiyle ilişkilendirilemez; tarayıcı başına bir beğeni sağlar. |
| `comments` | `post_id`, `parent_id` (tek seviye yanıt), `author_name` (takma ad), `body`, `is_staff_reply`, `status` (`pending` · `approved` · `rejected` · `spam`), `moderated_by`, `moderated_at`, `created_at` | E-posta ve IP saklanmaz. Gövde düz metin; sunucuda kaçışlanır, bağlantılar `rel="nofollow ugc"`. Ekip yanıtları yazarın profiline bağlanır. |
| `pages` | `slug`, `title`, `content_json`, `content_html`, `updated_at` | Hakkında, İletişim, Gizlilik, Yorum kuralları panelden düzenlenir. |
| `site_settings` | anahtar/değer (JSONB) | Site başlığı, sosyal hesaplar, ana sayfa düzeni, duyuru bandı. |
| `post_views_daily` | (`post_id`, `day`), `count` | "En çok okunanlar" için; kişisel veri tutmaz. |
| `audit_log` | `actor_id`, `action`, `target_type`, `target_id`, `details` (JSONB), `created_at` | Ekip eylemleri; yalnızca eklenir, yönetici bile silemez. |

---

## 4. URL yapısı

| Yol | Sayfa |
|---|---|
| `/` | Ana sayfa: öne çıkanlar, son yazılar, popüler yazılar, kategoriler |
| `/yazi/{slug}` | Yazı |
| `/kategori/{slug}` · `/etiket/{slug}` · `/yazar/{username}` | Liste sayfaları (`?sayfa=2` ile sayfalama) |
| `/ara?q=` | Arama sonuçları (`noindex`) |
| `/arsiv` | Tüm yazılar, aylara göre |
| `/hakkinda` · `/iletisim` · `/gizlilik` · `/yorum-kurallari` | Sabit sayfalar |
| `/panel/giris` · `/panel/sifremi-unuttum` · `/panel/davet/{token}` | Ekip girişi |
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

- [x] `compose.yaml`: `db` (`postgres:17`, sağlık kontrolü, kalıcı volume), tek seferlik `migrate` servisi ve `web`. Redis H2'de (hız sınırı), arka plan işçisi H3'te (zamanlanmış yayın), Caddy H10'da (TLS) eklenir; kullanılmayan servis şimdiden koşmasın.
- [x] Alembic kuruldu; mevcut şema ilk göç (`0001`). `add_missing_columns` ve `create_all` kaldırıldı. Göçler ayrı adımda çalışıyor; uygulama açılışta şemanın son sürümde olduğunu kontrol ediyor, değilse açılmıyor.
- [x] psycopg 3 ve bağlantı havuzu (bağlantı zaman aşımı 10 sn). İki rol (`deploy/postgres/init-db.sh`): `psikopedi_migrator` şemanın sahibi, `psikopedi_app` yalnızca satır okuyup yazabiliyor; `alembic_version` tablosuna da yazamıyor.
- [x] Eklentiler: `citext`, `unaccent`, `pg_trgm` (ilk göçte). ICU `tr-TR-x-icu` collation resmi Postgres imajında hazır geliyor; H3'te sıralamada kullanılacak.
- [x] Ayarlar ortam bazlı (`ENVIRONMENT`), geçersiz ayarda uygulama açılmıyor: PostgreSQL dışı URL, 32 karakterden kısa `JWT_SECRET`, üretimde HSTS kapalı. Staging ve üretimde `/docs` kapalı.
- [x] Testler gerçek PostgreSQL'e karşı çalışıyor: CI'da servis konteyneri, yerelde Compose'daki `psikopedi_test` veritabanı. Uygulama testlerde de yetkisiz rolle çalışıyor. İzolasyon transaction geri alma yerine her testten önce `TRUNCATE` ile: H7'deki eşzamanlı beğeni testleri gerçek commit gerektiriyor.
- [x] Eski SQLite verisini taşıyan komut: `python -m backend.cli import-sqlite psikopedi.db`. Id'leri koruyor (eski `?id=3` bağlantıları çalışsın), aynı slug'ı atlıyor, tekrar çalıştırılabiliyor.
- [x] `seed` komutu üretimde reddediyor.
- [x] CLI (`python -m backend.cli`): `seed`, `import-sqlite`. `create-admin` ve `revoke-sessions` H2'de, `reindex-search` H3'te, ilgili tablolarla birlikte eklenir.
- [x] Yedekleme (`scripts/backup.sh`, `age` ile şifreli `pg_dump`, 30 gün saklama) ve geri yükleme (`scripts/restore.sh`, yalnızca boş veritabanına) betikleri. Site dışı kopya ve zamanlama H10'da.
- [x] CI'a eklenenler: mypy, Ruff güvenlik kuralları (`S`), pip-audit, Trivy imaj taraması, tüm geçmişte gitleaks, CodeQL (Python + JS), Dependabot. Docker imajı Debian güvenlik yamalarıyla kuruluyor.
- [x] PostgreSQL'e geçince çıkan uç durumlar kapatıldı: integer sınırını aşan id, NUL karakterli girdi ve 200 karakteri aşan slug artık 500 yerine 404/422 dönüyor.

**Kabul kriterleri**
- [x] `docker compose up` ile boş bir volume'den site ve DB ayağa kalkıyor (yerelde doğrulandı; CI'da `docker` işi aynısını yapıyor).
- [x] `alembic upgrade head` boş bir DB'de ve taşınan veride hatasız çalışıyor; `alembic downgrade -1` son göçü geri alabiliyor. Test oturumu her seferinde `base`'e inip `head`'e çıkıyor; `alembic check` modellerle göçlerin uyuştuğunu test ediyor.
- [x] Tüm testler (74) PostgreSQL üzerinde yeşil; projede SQLite yalnızca eski verinin taşınması için okunuyor.
- [x] Yük testi (100 eşzamanlı, 2000 istek) PostgreSQL üzerinde sıfır hatayla geçti (yerelde, Docker Desktop: p50 502 ms, p95 2,4 sn; hız hedefi H10'da staging'de ölçülecek).
- [x] GitHub Actions'ta tüm işler yeşil (PR #3, 2026-11-28).

---

### H2 · Ekip hesapları, kimlik doğrulama ve yetki

**Amaç:** Yazar, editör ve yöneticilerin rol bazlı ve güvenli biçimde çalışabilmesi. Okurlar hesap açmaz; giriş yalnızca ekip içindir. Bu yüzden açık kayıt formu yoktur, ekibe davetle katılınır.

**Davet ve giriş**
- [x] Davet: yönetici e-posta, ad ve rol girer; kişiye tek kullanımlık, 48 saat geçerli bir bağlantı gider. Token bağlantının `#` sonrasında: tarayıcı bunu sunucuya hiç göndermez, erişim kayıtlarına düşmez. Kişi parolasını belirler, ardından 2FA kurmadan hiçbir şey yapamaz. Yeniden gönderilen davet eskisini geçersiz kılar.
- [x] Parola en az 12, en fazla 128 karakter; yaygın parolalar (Türkçe olanlar dahil), tek tip karakterler, yalnızca rakam ve e-posta adını/kullanıcı adını içeren parolalar reddediliyor.
- [x] "Şifremi unuttum": tek kullanımlık token, 30 dakika ömür; yeni istek eskisini iptal ediyor. Yanıt her durumda aynı, e-posta yanıttan sonra gönderiliyor. Hesap başına saatte en fazla 3 e-posta (sessizce), IP başına 10 istek. Sıfırlama tüm oturumları kapatıyor; 2FA yine gerekiyor.
- [x] Giriş iki adımlı: parola doğruysa 5 dakikalık bir bilet, sonra doğrulama kodu ya da kurtarma kodu. Oturum çerezi `__Host-` önekli, `HttpOnly`, `Secure`, `SameSite=Lax`. Girişte tarayıcıdaki eski oturum iptal ediliyor (session fixation). "Beni hatırla" 14 gün, aksi halde tarayıcı kapanınca biten çerez ve sunucuda 12 saat.
- [x] Parola değişince diğer tüm oturumlar kapanıyor, bu tarayıcı yeni token alıyor. Aktif oturumlar listelenip tek tek ya da "diğerlerini kapat" ile sonlandırılabiliyor.
- [x] Argon2id (K5). Taşınacak eski bcrypt hash'i olmadığı için (tek admin `.env`'deydi) bcrypt desteği eklenmedi; Argon2 parametreleri ileride güçlenirse hash girişte otomatik yenileniyor.
- [x] TOTP **herkes için zorunlu**: bir kod yalnızca bir kez kabul ediliyor, sırlar `SECRET_KEY`'den türetilen anahtarla şifreli saklanıyor, 10 kurtarma kodu hash'li ve tek kullanımlık. Bilet 5 yanlış koddan sonra geçersiz.
- [x] `python -m backend.cli create-admin` (ilk yönetici) ve `revoke-sessions`. `ADMIN_*` ve `JWT_*` değişkenleri, PyJWT ve bcrypt kaldırıldı.

**Yetki**
- [x] Roller ve izinler tek bir yerde (`backend/permissions.py`):

  | İzin | author | editor | admin |
  |---|:-:|:-:|:-:|
  | Kendi taslağını yazma, incelemeye gönderme | ✓ | ✓ | ✓ |
  | Her yazıyı düzenleme, yayınlama, öne çıkarma | | ✓ | ✓ |
  | Yorum moderasyonu, yorumlara ekip adına yanıt | | ✓ | ✓ |
  | Kategori, etiket, sabit sayfa yönetimi | | ✓ | ✓ |
  | Ekip ve rol yönetimi, site ayarları, denetim kaydı | | | ✓ |

  Tek kişilik bir ekipte bu kişi `admin` olur; roller ekip büyürse işe yarar.
- [x] Nesne düzeyinde kontrol: yazılar artık sahibini (`author_id`) tutuyor; yazar yalnızca kendi yazısını değiştirebiliyor. Kontrol sorguda: başkasının yazısı "yok" gibi 404 dönüyor. (Taslak gelene kadar, H3, yazarın oluşturduğu yazı doğrudan yayına giriyor.)
- [x] Yönetici kendi rolünü/durumunu değiştiremiyor, son yönetici kaldırılamıyor. Askıya alma oturumları anında kapatıyor; rol değişikliği bir sonraki istekte geçerli. Yönetici başkasının 2FA'sını sıfırlayabiliyor (oturumları kapanır, bir sonraki girişte yeniden kurar).

**Kötüye kullanıma karşı**
- [x] Compose'a `redis:7` (sağlık kontrolü, kalıcılık kapalı), `REDIS_URL` ayarı; CI'da servis konteyneri.
- [x] Redis tabanlı kayan pencere hız sınırı: başarısız giriş IP başına 20, hesap başına 10 (15 dk); 2FA kodu kullanıcı başına; sıfırlama isteği; yanlış davet/sıfırlama token'ı IP başına saatte 20. Anahtarlar HMAC'li: Redis'te e-posta ya da IP açık durmuyor. Redis erişilemezse istek 503 ile reddediliyor (sınırsız çalışmıyor). Yorum ve beğeni sınırları H7'de.
- [x] CSRF: oturuma bağlı token (oturum çerezinin HMAC'i), durum değiştiren her istekte `X-CSRF-Token` başlığı zorunlu. Ayrıca `/api/` altındaki her POST/PATCH/DELETE için `Origin`/`Sec-Fetch-Site` kontrolü: başka siteden gelen istek (giriş dahil, login CSRF'e karşı) 403.
- [x] Denetim kaydı: giriş, başarısız giriş, 2FA hatası, çıkış, oturum kapatma, davet, davet kabulü, rol/durum değişikliği, 2FA açma/sıfırlama, kurtarma kodu kullanımı, parola değişikliği/sıfırlama, yazı oluşturma/değiştirme/silme. Uygulama rolü kayıtları ekleyip okuyabiliyor, değiştiremiyor ve silemiyor (göçte yetkiyle).
- [x] Ayarlar: `SECRET_KEY` (≥32 karakter), `PUBLIC_BASE_URL`, oturum ve giriş sınırları, e-posta (`console`/`memory`/`smtp`). Staging ve üretim https, `Secure` çerez, SMTP ve yerel olmayan bir `SECRET_KEY` olmadan açılmıyor.

**Kabul kriterleri**
- [x] Her korumalı uç nokta için "yetkisiz → 401/403" ve "başka yazarın yazısı → 404" testleri var. Bir test, `/api/v1` altındaki her yolun bir erişim testine bağlı olduğunu kontrol ediyor: yeni bir uç nokta eklenip unutulursa test kırılıyor.
- [x] Herkese açık bir kayıt uç noktası yok (testle).
- [x] Bilinmeyen, yanlış parolalı, askıya alınmış ve davetli hesaplarla giriş aynı yanıtı veriyor; bilinmeyen e-postayla giriş, yanlış parolayla girişle aynı sürede (Argon2 her durumda çalışıyor; medyan oranı testle). Sıfırlama yanıtı her durumda aynı içerikte; e-posta yanıttan sonra gidiyor.
- [x] Parola değişikliğinden ve sıfırlamadan sonra eski oturum çerezi 401 alıyor (testle).
- [x] 2FA'sı olmayan hesap yalnızca 2FA kurabiliyor; diğer her uç nokta `mfa_setup_required` ile 403. Panelin bu kodu görünce kurulum ekranını açması H5'te.
- [x] Hız sınırları iki uygulama örneği arasında ortak (testle: başarısız denemeler iki örnekte toplanıyor).
- [x] Uçtan uca yerelde: `docker compose up`, `create-admin`, giriş, 2FA kurulumu, yazı oluşturma, davet (e-posta loga düşüyor), başka siteden istek reddi, çıkış. 156 test, yük testi sıfır hata, pip-audit ve Trivy temiz.
- [x] GitHub Actions'ta tüm işler yeşil (PR #3, 2026-11-28).

---

### H3 · İçerik modeli ve yayın akışı

**Amaç:** Yazının taslaktan yayına güvenli ve kontrollü bir yolculuğu; öne çıkarma, zamanlama ve geri alma.

- [x] `posts`, `categories`, `tags`, `post_tags`, `post_revisions`, `slug_redirects`, `post_sources`, `pages`, `site_settings` tabloları (göç `0003`). Eski `articles` tablosu id'leriyle `posts`'a taşındı (HTML temizlenerek, hepsi yayında), sonra kaldırıldı; geri alma da veriyi geri taşıyor. Varsayılan 5 kategori göçle ekleniyor.
- [x] Durum makinesi tek bir yerde (`backend/publishing.py`), geçişler testli: `submit`, `withdraw` (yazar, kendi yazısı); `publish`, `schedule`, `unschedule`, `unpublish`, `archive`, `restore` (editör). Yazar metnini yalnızca taslak ya da incelemedeyken değiştirebiliyor; yayındaki yazıyı yalnızca editör değiştirip silebiliyor. Yeniden yayınlamada ilk yayın tarihi korunuyor. Yayından çıkan yazı öne çıkanlardan da çıkıyor.
- [x] Arka plan işçisi: `python -m backend.worker`, Compose'da `worker` servisi (nabız dosyasıyla sağlık kontrolü). Tek periyodik iş için `arq` gereksizdi: işçi 30 saniyede bir çalışan sade bir döngü, PostgreSQL advisory lock ile birden fazla işçi güvenle çalışabiliyor. Görsel işleme (H4) bir iş kuyruğu gerektirirse orada karar verilecek.
- [x] Zamanlanmış yayın: işçi `scheduled_at <= now()` yazıları yayınlıyor ve denetim kaydına (aktörsüz) yazıyor. Zamanlama saat dilimi olmadan kabul edilmiyor; geçmiş bir tarih reddediliyor. UTC saklanıyor; gösterimde `Europe/Istanbul` (UTC+3) H5/H6'da.
- [x] Öne çıkarma: `is_featured` + `featured_rank`; `PUT /api/v1/admin/featured` sıralı listeyi (en fazla 5, yalnızca yayındaki yazılar) tek seferde değiştiriyor, `GET /api/featured` sırayla dönüyor. Sürükle-bırak arayüzü H5'te.
- [ ] Sabitleme (kategori sayfasında en üste): isteğe bağlıydı; ihtiyaç olursa H6'da eklenir.
- [x] Revizyonlar: her kayıtta sürüm; aynı kişinin 10 dakika içindeki kayıtları (otomatik kayıt) tek sürümde birleşiyor. Sürümler listelenip açılabiliyor ve geri yüklenebiliyor (geri yükleme de yeni bir sürüm). Karşılaştırma ekranı H5'te.
- [x] İyimser kilit: her yazının `version`'ı var; eski sürüme dayanan kayıt 409 alıyor (iki kişi aynı yazıyı düzenlerse veri kaybı olmasın).
- [x] Slug: yayından önce başlığı izliyor; ilk yayından sonra değişirse eski adres `slug_redirects`'e yazılıyor ve 301 ile yönleniyor. Başka bir yazı, hâlâ yönlenen eski bir adresi alamıyor.
- [x] İçerik hattı (`backend/content.py`): editör JSON'u sunucuda HTML'e çevriliyor (her metin kaçışlanıyor, desteklenmeyen düğüm 422), ardından `nh3` izin listesiyle temizleniyor. Doğrudan gelen HTML de aynı temizleyiciden geçiyor. Desteklenen bloklar: H2–H4, paragraf, liste, alıntı, öne çıkan alıntı, ayraç, kod, tablo, görsel (hizalama: sol/orta/sağ/geniş; boyut: küçük/orta/büyük/tam; altyazı ve kaynak), 2–3 görsellik galeri, bilgi/uyarı/alıştırma kutusu, YouTube (iframe yok; tıklanınca `youtube-nocookie.com` oynatıcısı H6'da). Bağlantılar yalnızca http(s), mailto, site yolu ve #çapa; görseller yalnızca https ya da site yolu. Okuma süresi, düz metin ve içindekiler (H2/H3, benzersiz çapa id'leri) aynı adımda üretiliyor. `python -m backend.cli rerender` temizleyici değişirse hepsini yeniden üretiyor.
- [x] Türkçe tam metin arama: `search_vector` üretilmiş kolon (başlık A, özet B, içerik C), `turkish` yapılandırması + `unaccent` (değişmez sarmalayıcıyla), GIN indeksi. Sorgu sözcükleri kök öneki olarak aranıyor ("ilişkiler" → "İlişkisi"). Yazım hatalarına karşı başlıkta `pg_trgm` benzerliği, kendi GIN indeksiyle. Sonuçlar alaka sırasıyla.
- [x] "Son güncelleme" tarihi yalnızca içerik değişince ilerliyor; "küçük değişiklik" (yazım düzeltmesi) tarihi değiştirmiyor. İsteğe bağlı kaynakça (en fazla 30, https bağlantılı).
- [x] Silme yumuşak (`deleted_at`): çöp kutusu listesi ve geri alma var; kalıcı silme yalnızca yöneticide ve yalnızca çöp kutusundaki yazı için.
- [x] Herkese açık her sorgu tek bir koşuldan geçiyor (`repository.is_public()`: yayında, silinmemiş, `published_at <= now()`).
- [x] Kategori yönetimi (renk, illüstrasyon, sıra, SEO alanları; içinde yazı olan kategori silinemiyor), etiket yönetimi (büyük/küçük harf duyarsız, yeniden adlandırma, silme). Yazar mevcut etiketleri kullanabiliyor, yenisini editör ekliyor.
- [x] Sabit sayfalar (`PUT /api/v1/admin/pages/{slug}`, `GET /api/pages/{slug}`), aynı içerik hattıyla.
- [x] Site ayarları: `identity`, `announcement`, `social`, `menu` anahtarları sabit şemalarla (bağlantılar yalnızca https ya da site yolu); `GET /api/settings` herkese açık.
- [x] Mevcut ön yüzün okuduğu alanlar (`/api/articles`, `summary`, `content`, `date`, `category`...) aynen korunuyor; yeni alanlar yanlarına eklendi. Ön yüz H6'da sunucu tarafı render'a geçecek.

**Kabul kriterleri**
- [x] Taslak, incelemedeki, zamanlanmış, arşivlenmiş ve çöp kutusundaki yazılar tek yazı (slug ve id ile), liste, arama, etiket filtresi, etiket listesi ve kategori sayılarında görünmüyor (her durum için test). Sitemap ve RSS H8'de aynı `is_public()` koşulunu kullanacak.
- [x] `<script>`, `onerror`, `onload`, `javascript:` (büyük/küçük harf karışık dahil), `data:` bağlantısı, `style` içinde `expression`/`url(javascript:)`, iframe, object, form, SVG ve mXSS örneği `content_html`'e ulaşmıyor (12 örnekli test).
- [x] "kaygi", "KAYGI", "Kaygı", "kaygılar", "kaygıların", "uyku" ve "ilişkiler" aramaları "Kaygı ve Uyku İlişkisi" yazısını buluyor; "sinir koymk" yazım hatası da doğru yazıyı buluyor.
- [x] Zamanlanan yazı, saat taklit edilerek tam zamanında yayına giriyor (test); gerçek yığında işçi 20 saniye sonraya zamanlanan yazıyı kendiliğinden yayınladı.
- [x] Slug değiştirilen yazının eski adresi 301 ile yenisine gidiyor (test ve uçtan uca).
- [x] 242 test, mypy, Ruff, pip-audit, Trivy temiz; yük testi sıfır hata; mevcut ön yüz yeni API ile konsol hatası olmadan çalışıyor.
- [x] GitHub Actions'ta tüm işler yeşil (PR #3, 2026-11-28).

---

### H4 · Medya yönetimi

**Amaç:** Yazarın görselleri güvenle yükleyip yeniden kullanabilmesi; okura hızlı ve doğru boyutta görsel sunmak.

- [x] Yükleme (`POST /api/v1/admin/media`): en fazla 10 MB (`Content-Length` önceden de kontrol ediliyor), kişi başına saatte 60 yükleme. Tür dosyanın ilk baytlarından belirleniyor; dosya adına ve tarayıcının bildirdiği türe bakılmıyor. Pillow yalnızca o türün çözücüsüyle açıyor (başka bir biçim gizlice çözülemiyor). İzinli: JPEG, PNG, WebP, GIF (hareketli olanların ilk karesi). SVG, HTML, PDF, çalıştırılabilir dosya reddediliyor.
- [x] Yeniden kodlama (`backend/images.py`): piksellerden yeni dosya üretiliyor. EXIF (kamera, GPS konumu), gömülü profiller ve dosya sonuna eklenmiş baytlar kalmıyor; kamera yönü uygulanıyor; renkler sRGB'ye çevriliyor. 40 megapiksel ve kenar başına 12.000 piksel sınırı, pikseller çözülmeden kontrol ediliyor (decompression bomb).
- [x] Varyantlar: 480, 960, 1600 px WebP (asla büyütülmüyor), saydam görsellerde PNG, diğerlerinde JPEG yedeği ve odak noktasına göre kırpılmış 1200×630 sosyal önizleme. **Plandan sapma:** işleme işçide değil, yükleme isteğinin içinde yapılıyor: 4000×3000 bir fotoğraf ~1 saniye sürüyor ve sınırlar işlemi sınırlı tutuyor. Böylece "işleniyor" durumu ve iş kuyruğu gerekmedi.
- [x] Depolama (`backend/storage.py`): yerel disk (Compose'da `media` volume'ü). Adresler `/<rastgele id>/<dosya-adı>-<boyut>.webp`: rastgele kısım tahmin edilemez, okunabilir kısım görsel aramasına yardım eder. Anahtar deseni sıkı; dizin dışına çıkış testli. **S3 uyumlu depolama** barındırma kararıyla birlikte H10'a kaldı; arayüz küçük, değiştirmesi kolay.
- [x] Sunum (`/media/...`): `Cache-Control: immutable` (dosya adları hiç değişmiyor), `Content-Security-Policy: default-src 'none'; sandbox`, `nosniff`, `Cross-Origin-Resource-Policy: same-site`. Üretimde Caddy doğrudan sunacak (H10).
- [x] Medya kütüphanesi API'si: listeleme, arama (alt metin, altyazı, dosya adı), "benim yüklediklerim", "kullanılmayanlar" filtresi; alt metin/altyazı/kaynak/odak noktası düzenleme (odak noktası değişince sosyal önizleme yeniden kırpılıyor). Kütüphane ekip içinde ortak; düzenleme ve silme yükleyene ve editöre açık. Aynı dosya ikinci kez yüklenirse ilk kayıt dönüyor. Izgara görünümü H5'te.
- [ ] Alt metin, yayın kontrol listesinde zorunlu: kontrol listesi H5'te.
- [x] Kullanımdaki görsel silinemiyor (409 ve nerede kullanıldığının listesi): kapak, yazı metni (çöp kutusundakiler dahil), sabit sayfa ve avatar. `GET /api/v1/admin/media/{id}/usage` aynı listeyi veriyor. Silinen görselin dosyaları da siliniyor.
- [x] Yazıda görsel: editör düğümü `mediaId` taşıyor; sunucu bunu `<picture>` (WebP `srcset` + `sizes`, JPEG/PNG yedeği, `width`/`height`, `loading="lazy"`, `decoding="async"`) olarak üretiyor. Alt metin ve altyazı verilmezse görselin kütüphanedeki bilgisi kullanılıyor. **Başka sitelerden görsel artık kabul edilmiyor:** editörde hata, doğrudan gelen HTML'de temizleyici siliyor (okurlar üçüncü taraf görsellerle izlenemesin; H9'da CSP `img-src 'self'` olabilsin).
- [x] Kapak kütüphaneden (`cover_media_id`); yazıya özel kapak alt metni, boşsa görselin alt metni. Herkese açık API kapağı `cover` nesnesiyle (srcset, boyutlar, sosyal önizleme, odak noktası) veriyor; eski `image_url` alanı korunuyor.
- [x] Avatarlar (`PUT/DELETE /api/v1/auth/avatar`): 256×256 kare (yüz için biraz yukarıdan kırpılıyor), aynı güvenlik hattı; kütüphanede görünmüyor; yenisi gelince eskisinin dosyaları siliniyor. Yazar bilgisinde `avatar` adresi var.
- [x] Kapak görseli olmayan yazılar için illüstrasyon + başlıktan otomatik Open Graph görseli: H8'de Pillow ile çiziliyor (`backend/og.py`, `/og/yazi/{slug}.jpg`, `/og/kategori/{slug}.jpg`, `/og/site.jpg`; kategori çizimleri `backend/og/*.png` olarak hazır, SVG dönüştürücü gerekmedi). Kapak görseli olan yazıların sosyal önizlemesi H4'ten hazır.
- [x] Yedekleme: `scripts/backup.sh`, `BACKUP_MEDIA_DIR` verilirse görselleri de şifreli arşivliyor.

**Kabul kriterleri**
- [x] `.jpg` uzantılı HTML ve SVG dosyası reddediliyor; EXIF'li (GPS'li) fotoğrafın hiçbir çıktısında EXIF ya da kamera bilgisi yok; 20.000×20.000 piksellik PNG (başlığı büyük, dosyası küçük) reddediliyor. Ayrıca yarım dosya, PDF, çalıştırılabilir dosya ve 10 MB üstü dosya da testli.
- [x] Yazı içindeki görseller `srcset`/`sizes`, `width`/`height`, `loading="lazy"` ile geliyor (test ve tarayıcıda: tarayıcı WebP'yi seçiyor). Kapağın `fetchpriority="high"` ile gelmesi sayfa şablonunun işi; sunucu tarafı render ile H6'da.
- [x] 274 test, mypy, Ruff, pip-audit temiz; gerçek yığında H3 verisinin üzerine göç sorunsuz uygulandı; uçtan uca yükleme, kapak, yazı içi görsel ve silme koruması çalışıyor.
- [x] GitHub Actions'ta tüm işler yeşil (PR #3, 2026-11-28).

---

### H5 · Yönetim paneli ve editör deneyimi

**Amaç:** Teknik olmayan bir yazarın yazı ve görselleri istediği gibi düzenleyip, yayından önce kontrol edip, güvenle yayınlayabilmesi.

**Panel iskeleti**
- [x] `/panel` altında tek sayfalık uygulama (`panel/`: Vite + React 19 + TypeScript + Tiptap 3). Türkçe arayüz, çizgi roman temasının sakinleştirilmiş hâli; dar ekranda açılır menü. FastAPI derlenmiş dosyaları sunuyor (`backend/routers/panel.py`): her `/panel/...` adresi `index.html`'e düşüyor, hash'li dosyalar kalıcı önbellekte, hepsi `X-Robots-Tag: noindex`. Docker imajı paneli ayrı bir Node aşamasında derliyor; son imajda Node yok.
- [x] Giriş akışları: e-posta/parola, doğrulama kodu ya da kurtarma kodu; ilk girişte QR kodlu 2FA kurulumu ve kurtarma kodlarını indirme/kopyalama; davet (`/panel/davet#token`) ve parola sıfırlama (`/panel/sifre-sifirla#token`) ekranları; token sayfa açıldıktan sonra adres çubuğundan siliniyor.
- [x] Pano: durumlara göre sayılar, inceleme bekleyenler, zamanlananlar, son taslaklar. Onay bekleyen yorumlar H7'de, okunma sayıları H8'de eklendi ("En çok okunanlar" panosu).
- [x] Yazı listesi: durum, kategori, yazar (editörlere `GET /api/v1/team/directory`), başlıkta arama, sayfalama, çöp kutusu görünümü; editörlere toplu işlem (arşivle, kategoriye taşı, çöpten geri al, yöneticiye kalıcı sil).

**Editör**
- [x] Tiptap: ara/alt/küçük başlık (H2–H4), kalın, italik, altı çizili, üstü çizili, bağlantı (yalnızca https, mailto, site yolu), madde ve numaralı liste, alıntı, ayraç, tablo (satır/sütun ekle-sil), kod; geri al/yinele.
- [x] Görsel bloğu: kütüphaneden seçme ya da editöre sürükle-bırak/yapıştır ile yükleme (önce kütüphaneye gidiyor). Seçilince hizalama (sola, ortaya, sağa, geniş), boyut (küçük, orta, büyük, tam), alt metin, altyazı, kaynak; alt metni eksik görselde kırmızı uyarı. 2–3 görsellik galeri. Başka sitelerden yapıştırılan görseller düşüyor.
- [x] Özel bloklar: bilgi / uyarı / alıştırma kutusu, öne çıkan alıntı, YouTube (adres yapıştırılıyor; okur tıklayana kadar YouTube'dan bir şey yüklenmiyor). Düğüm adları ve öznitelikleri sunucudaki çizimle (`backend/content.py`) birebir aynı.
- [x] Otomatik kayıt: taslaklarda son değişiklikten 3 saniye sonra; Ctrl+S; "Kaydediliyor / Kaydedildi 12:03 / Kaydedilemedi" göstergesi; kaydedilmemiş değişiklikle sayfadan çıkarken uyarı. **Yayındaki yazılar elle kaydediliyor** ("Değişiklikleri yayınla"), çünkü değişiklik anında okura gider; "küçük düzeltme" seçeneği "son güncelleme" tarihini değiştirmiyor. Başka biri arada kaydettiyse (409) kayıt duruyor ve "güncel hâli yükle" uyarısı çıkıyor; kimsenin değişikliği sessizce ezilmiyor. İlk kayıtta yazı oluşturulurken yazılmaya devam edilen metin kaybolmuyor.
- [x] Yan panel: durum ve eylemler, kontrol listesi, kategori, etiketler (otomatik tamamlama; yeni etiketi yalnızca editör oluşturabiliyor), kapak görseli ve kapak alt metni, adres (slug), yorumlara açık/kapalı, yazar, kaynakça. Öne çıkarma ayrı ekranda.
- [x] SEO paneli: arama başlığı (60) ve açıklaması (160) sayaçlı; Google sonuç önizlemesi; sosyal medya kartı önizlemesi (kapağın 1200×630 kırpımıyla); kanonik adres; `noindex`.
- [x] Önizleme: yazı, sitenin kendi sayfasında masaüstü ve telefon genişliğinde açılıyor. Paylaşılabilir bağlantı imzalı, 7 gün geçerli, başka bir yazıya taşınamıyor, çöpe giden yazıda çalışmıyor; sayfa `noindex`. Bunun için herkese açık sayfaların yalnızca sitenin kendisi tarafından çerçevelenmesine izin verildi (`frame-ancestors 'self'`); panel ve API hiç çerçevelenemiyor.
- [x] **Yayın kontrol listesi** (`backend/checklist.py`), sunucuda da zorunlu: hata düzeyinde başlık, özet 50–160 karakter, metin, tüm görsellerde alt metin, site içi bağlantıların açılması, arama açıklaması; uyarı düzeyinde ara başlık ve kapak görseli. Eksik varken "Yayınla" ve "Zamanla" pasif; API de 409 ile reddediyor. Maddeye tıklayınca ilgili alana gidiliyor.
- [x] Eylemler role ve duruma göre: incelemeye gönder / geri çek, yayınla, zamanla (İstanbul saatiyle tarih seçici), zamanlamayı kaldır, yayından kaldır, arşivle, arşivden çıkar, çöp kutusuna taşı. Hepsi denetim kaydında.
- [x] Sürüm geçmişi: sürümler listesi, seçilen sürümle şimdiki metin arasındaki sözcük farkı (silinen/eklenen), geri yükleme.

**Diğer ekranlar**
- [x] Öne çıkanlar: sürükle-bırak ile sıralama (ilk yazı büyük yuva), yayındaki yazılardan ekleme, en fazla 5.
- [ ] Yorum moderasyonu: yorumlar H7'de geliyor; ekranı onunla birlikte.
- [x] Medya: sürükle-bırak çoklu yükleme, arama, "yüklediklerim" ve "kullanılmayanlar" filtreleri; görsele tıklayınca odak noktası seçimi ve sosyal medya kırpımının önizlemesi, alt metin/altyazı/kaynak, kullanıldığı yerler, kullanılmıyorsa silme.
- [x] Kategoriler (ad, açıklama, renk, çizim, sıra; içinde yazı olan silinemiyor) ve etiketler (ekle, yeniden adlandır, sil); sabit sayfalar (önerilen: Hakkında, İletişim, Gizlilik, Yorum kuralları) aynı editörle; site ayarları (kimlik, duyuru bandı, sosyal hesaplar, menü bağlantıları).
- [x] Ekip: davet, rol değiştirme, askıya alma/etkinleştirme, daveti yenileme, 2FA sıfırlama; kişi kendi rolünü ve durumunu değiştiremiyor.
- [x] Denetim kaydı görüntüleyici (yalnızca yönetici), sayfalı, Türkçe işlem adlarıyla.
- [x] Hesabım: profil fotoğrafı, parola değiştirme, açık oturumlar (tek tek ya da "diğer tüm cihazlardan çık"), yeni kurtarma kodları.

**Kabul kriterleri**
- [x] Planın senaryosu tarayıcıda otomatik test olarak çalışıyor (`tests/e2e/test_panel.py`): iki görsel yüklenip biri sola küçük, biri tam genişlikte, ikisi de altyazılı yerleştiriliyor; kayıt, kontrol listesinin "Yayına hazır" olması, önizlemede iki görselin doğru sınıf ve altyazıyla görünmesi, yarın 09:00'a zamanlama ve yazının henüz herkese açık olmaması. "Panelin hiç anlatılmadığı biri" denemesi müşteriyle yapılacak (H11'deki eğitimden önce).
- [x] Kontrol listesi eksikken "Yayınla" pasif, eksikler listeleniyor; API de aynı kuralla reddediyor (test).
- [x] Playwright testleri (4): yazı oluşturma → önizleme → zamanlama; oluşturma → yayın → sitede görünme; yazarın yayınlayamayıp incelemeye gönderebilmesi ve yönetim menülerini görmemesi; oturumsuz panelin giriş ekranında istek döngüsüne girmemesi. Her testte tarayıcıda yakalanmamış JavaScript hatası olmadığı da kontrol ediliyor. CI'da ayrı `e2e` işi. Yorum moderasyonu testi H7'de.
- [x] Panel `noindex` (başlık ve meta etiketi); giriş yapmamış biri `/panel`'de giriş ekranını görüyor. `robots.txt` H8'de yapıldı.
- [x] Sunucu tarafında: oturum gerektiren her `/api/v1` yolu, API şemasından otomatik üretilen bir testle oturumsuz istekte 401 döndürüyor (yeni bir uç nokta kendiliğinden kapsanıyor).
- [x] GitHub Actions'ta tüm işler yeşil (PR #3, 2026-11-28).

**Bu hedefte yakalanan hatalar:** (1) "her yol bir erişim testine bağlı" testi, bu FastAPI sürümü alt router'ları `app.routes`'ta göstermediği için hiçbir yolu görmüyordu ve boşuna geçiyordu; artık API şemasını kullanıyor ve boş listede kırılıyor. (2) Oturumsuz panel, oturum kontrolü 401 alınca sonsuz istek döngüsüne giriyordu. (3) Araç çubuğu düğmeleri her tuşta yeniden oluşturulduğu için tıklamalar kaybolabiliyordu. (4) Yazı açılır açılmaz "kaydedilmemiş değişiklik" görünüyordu. (5) Sitenin kendi güvenlik başlığı önizleme çerçevesini engelliyordu. Hepsi düzeltildi ve testle korunuyor.

---

### H6 · Sunucu tarafı render ve blog arayüzü

**Amaç:** Müşterinin beğendiği kimliği koruyarak siteyi gerçek bir blog gibi okunur, gezilir ve hızlı hâle getirmek.

**Tasarım yönü:** Kalın çizgiler, sert gölgeler, pastel kategori renkleri ve karakterler kalır. Değişen şey hiyerarşi: içerik öne çıkar, dekor geri çekilir. Kartlarda çizgi ve gölge inceltilir; okuma alanında beyaz zemin ve rahat tipografi kullanılır.

**Altyapı**
- [x] Jinja2 şablonları: `base.html` (header, footer, meta blokları), bileşen makroları (yazı kartı, kategori çipi, sayfalama, yazar kutusu, breadcrumb).
- [x] Tasarım belirteçleri (`tokens.css`): renk, boşluk, tipografi ölçeği, gölge. Mevcut `style.css` bileşenlere bölündü (`base`, `components`, `pages`).
- [x] Fontlar kendi sunucumuzdan (WOFF2, yalnızca Latin + Türkçe karakter alt kümesi, `font-display: swap`, ana fontta preload). Inter 25 KB, Rubik 31 KB; `scripts/build_fonts.py` ile üretildi.
- [x] JS ve CSS derlemesi: hash'li adresler, `Cache-Control: immutable`, gzip. Derleyici gerekmedi: CSS parçaları sunucuda tek dosyada birleşip küçültülüyor (adında içerik özeti), JS tek küçük dosya (`?v=` özeti). GSAP tamamen kalktı; birkaç animasyon CSS ile, `prefers-reduced-motion`'a saygılı (DECISIONS.md D13).
- [ ] İsteğe bağlı karanlık mod: sistem tercihine uyar, elle değiştirilebilir. Yapılmadı; renkler belirteçlerde olduğu için sonradan eklemesi kolay. Müşteri isterse (PLAN §7 soru 6).

**Sayfalar**
- [x] **Header:** logo; kategoriler menüsü (mobilde açılır menü); arama simgesi. Okur girişi olmadığı için hesap menüsü yok; ekip için giriş bağlantısı yalnızca footer'da küçük bir bağlantı olarak durur (ya da hiç görünmez, `/panel` adresinden girilir). Seçilen: görünmez. Kategoriler menüsü `<details>`: JavaScript olmadan da açılıyor.
- [x] **Ana sayfa:** dev hero küçülür ve kısa bir karşılama bandına dönüşür. Altında: büyük öne çıkan yazı + 2–4 ikincil öne çıkan; "Son yazılar" listesi (sayfalamalı); yan sütunda (mobilde altta) "En çok okunanlar", "En çok beğenilenler", kategoriler; kategori şeridi; alt kısımda kısa "Hakkında". "En çok okunanlar" (okunma sayısı, H8'de yapıldı) ve "En çok beğenilenler" (beğeni, H7'de yapıldı) veri olunca eklenecek; şimdilik yan sütunda arama, kategoriler ve etiketler var.
- [x] **Yazı sayfası:** breadcrumb; kategori çipi; başlık; yazar (avatar, ad); yayın ve güncelleme tarihi; okuma süresi; kapak (yükseklik sınırlı, illüstrasyon küçültülmüş); 65–72 karakterlik satır genişliği ve 18–20 px gövde metni; içindekiler (uzun yazılarda; masaüstünde yapışkan yan sütun, mobilde katlanır); okuma ilerleme çubuğu; özel blokların stilleri; kaynakça (varsa); etiketler; beğeni butonu; paylaşım (WhatsApp, X, LinkedIn, bağlantı kopyala; izleyici betik yok, düz bağlantılar); yazar kutusu; önceki/sonraki yazı; benzer yazılar; yorumlar; sonda kısa not ("Bu yazı kişisel okumalara dayanır, bilgi amaçlıdır; profesyonel destek yerine geçmez"). Beğeni butonu ve yorumlar H7'de. YouTube videoları tıklanınca yükleniyor (`youtube-nocookie.com`).
- [x] **Kategori, etiket, yazar sayfaları:** başlık, açıklama, illüstrasyon ya da avatar, yazı listesi, sayfalama.
- [x] **Arama sayfası:** sonuç sayısı, vurgulu eşleşmeler (`ts_headline`), boş sonuçta öneriler.
- [x] **Arşiv sayfası:** yıllara ve aylara göre.
- [x] **Hata sayfaları:** 404 (illüstrasyonlu, arama kutusu ve popüler yazılarla), 429, 500.
- [x] **Footer:** kategoriler, sabit sayfalar (gizlilik dahil, panelde oluşturulunca), sosyal hesaplar, kısa bilgi notu. RSS bağlantısı RSS ile birlikte H8'de eklendi.
- [x] Rastgele yazı: sunucuda `/rastgele` yönlendirmesi (100 yazı çekmeden).

**Erişilebilirlik (WCAG 2.1 AA)**
- [x] Renk kontrastı (özellikle pastel zeminlerde metin), görünür odak, klavyeyle tam gezinme, anlamlı başlık sırası, form etiketleri ve hata mesajları, `aria-live` bildirimleri, mobilde 44 px dokunma hedefleri. axe (Playwright, masaüstü ve telefon, 8 sayfa) ciddi/kritik ihlal bulmuyor; Lighthouse erişilebilirlik 100.

**Kabul kriterleri**
- [x] JavaScript kapalıyken bile tüm herkese açık sayfalar okunabiliyor ve gezilebiliyor (beğeni ve yorum gönderme hariç; bot koruması JavaScript gerektiriyor). Playwright testi JavaScript kapalı tarayıcıda ana sayfa → yazı → kategori → arama → menü yolunu geziyor.
- [x] Lighthouse (mobil, staging): Performans ≥ 90, Erişilebilirlik ≥ 95, En İyi Uygulamalar ≥ 95, SEO = 100. Bu eşikler CI'da Lighthouse CI ile korunuyor (`lighthouse` işi, `lighthouserc.json`, 4 sayfa × 3 ölçüm). CI'da (PR #4): dört sayfada da 100 / 100 / 100 / 100. İlk çalışmada yazı sayfasında CLS 0,17 çıktı (geç gelen font metni kaydırıyordu); düzeltildi. Staging'de yeniden ölçülecek (H10).
- [x] Core Web Vitals hedefleri: LCP < 2,5 sn, CLS < 0,1, INP < 200 ms. Laboratuvarda (Lighthouse CI, mobil): LCP 1,38 sn, CLS 0, TBT 0 ms (INP laboratuvarda ölçülmüyor; TBT 0 ve tek küçük betik onu düşük tutar). Gerçek kullanıcı verisi yayından sonra.
- [x] axe ile ciddi ya da kritik erişilebilirlik ihlali yok (Playwright testinde): 8 sayfa, masaüstü ve telefon boyutunda; aynı testte hiçbir sayfa yatay kaydırma gerektirmiyor.
- [ ] Müşteri yeni tasarımı onayladı (ekran görüntüleri ve staging bağlantısıyla). Ekran görüntüleri hazır (`docs/screenshots/`); staging H10'da.
- [x] GitHub Actions'ta tüm işler yeşil (PR #4, 2026-11-28).

**Bu hedefte yakalanan hatalar:** (1) Belgeler kapalıyken `/openapi.json` sabit sayfa yoluna düşüp 422 dönüyordu; site yollarındaki geçersiz adresler artık 404. (2) Kapak görseli kutusundan taşıyordu. (3) Panelin iki görselli e2e testi H5'ten beri zamanlamaya bağlıydı (KNOWN_ISSUES K17); düzeltildi. (4) CI'da Lighthouse: geç gelen font CLS 0,17 yapıyordu; fontlar artık önceden yükleniyor ve `font-display: optional`. (5) Site sayfaları HEAD isteğine 405 veriyordu (tarayıcı botları ve izleme araçları HEAD kullanır); artık 200. (6) Fotoğrafsız yazılarda kategori çizimi geniş ekranda kutudan taşıyordu.

---

### H7 · Etkileşim: beğeni ve yorum

**Amaç:** Okurların hesap açmadan beğenip yorum yazabilmesi; bunun spam ve kötüye kullanıma karşı yönetilebilir olması.

**Hesapsız etkileşimin bedeli:** Giriş olmadığı için "bir kişi bir beğeni" kesin olarak sağlanamaz; "bir tarayıcı bir beğeni" sağlanır. Tarayıcı verisini silen biri tekrar beğenebilir. Bir blog için bu kabul edilebilir bir bedel. Yorumlarda ise kimin yazdığı doğrulanamadığı için güvenlik ağı ön moderasyondur.

**Beğeni**
- [x] Beğeni butonu: ilk tıklamada tarayıcıda rastgele bir ziyaretçi kimliği üretilir (`localStorage`); sunucuya yalnızca bunun hash'i gider. Çerez kullanılmaz. Veritabanı bu hash'in de HMAC'ini saklar (`crypto.visitor_key`).
- [x] Aç/kapa: (`post_id`, `visitor_hash`) birincil anahtarıyla tarayıcı başına bir beğeni; sayaç aynı transaction içinde güncellenir. İyimser arayüz güncellemesi, hata olursa geri alınır.
- [x] Hız sınırı: IP başına dakikada ve saatte üst sınır (yalnızca Redis'te, kısa ömürlü; 30/dk, 300/saat). Aşırı beğeni gelen yazılarda uyarı (panelde): son bir saatte 50'den fazla beğeni alan yazılar panoda görünüyor.

**Yorumlar**
- [x] Form: takma ad (zorunlu, en fazla 40 karakter) ve yorum (en fazla 2000 karakter). E-posta istenmez.
- [x] Gövde düz metin. Satır sonları korunur, bağlantılar otomatik bağlantıya çevrilir ve `rel="nofollow ugc noopener"` alır. HTML kabul edilmez.
- [x] **Tüm yorumlar ön moderasyonlu:** ekip onaylamadan yayınlanmaz. Gönderen "Yorumun onaylandıktan sonra yayınlanacak" mesajını görür.
- [x] Tek seviye yanıt. Ekip yanıtları "Yazar" rozetiyle ve yazar profiline bağlı görünür; ekip yanıtları ön moderasyondan geçmez.
- [x] Spam koruması: Cloudflare Turnstile (görünmez mod), honeypot alanı, formun çok hızlı doldurulmasını yakalayan zaman kontrolü, IP başına hız sınırı (ör. dakikada 2, günde 20), Türkçe küfür/hakaret listesiyle işaretleme, tekrarlanan içerik tespiti. İşaretlenen yorumlar moderasyon kuyruğunda üstte görünür. Turnstile betiği yalnızca okur yorum yazmaya başlayınca yükleniyor; Cloudflare'e IP gönderilmiyor; Cloudflare yanıt vermezse yorum reddediliyor. Gerçek Turnstile anahtarlarıyla deneme staging'de (anahtar müşterinin Cloudflare hesabından, H10).
- [x] Yazı başına "yorumlara kapat" seçeneği; belirli bir süreden eski yazılarda otomatik kapatma (isteğe bağlı): site ayarlarında "N günden eski yazılarda kapat".
- [x] Yorum formunun altında kısa not: "Yorumlar herkese açıktır; kendinle ilgili özel bilgileri paylaşmamanı öneririz." ve yorum kurallarına bağlantı.
- [x] Yorumunun silinmesini isteyen biri için yol: iletişim sayfasından talep, ekip panelden siler. Panelde yeni "Yorumlar" ekranı: onay bekleyen/yayında sekmeleri, onay, silme (yanıtlarıyla), ekip yanıtı, toplu işlem; panoda bekleyen ve şüpheli yorum sayısı.

**Kabul kriterleri**
- [x] Aynı ziyaretçi kimliğiyle aynı yazıya eşzamanlı 20 beğeni isteği sonunda sayaç 1 (testle: 20 eşzamanlı HTTP isteği).
- [x] Yorumdaki `<img src=x onerror=alert(1)>` metin olarak görünüyor, çalışmıyor (testle; takma ad da kaçışlı).
- [x] Onaylanmamış yorum herkese açık sayfada, API'de ve sayaçta görünmüyor (testle; ana sayfa ve kategori listeleri dahil).
- [x] Veritabanında okurlara ait e-posta ya da IP adresi yok (şema testiyle).
- [x] Bot koruması tokenı olmayan ya da honeypot alanı dolu gelen yorum reddediliyor (testle; ayrıca çok hızlı, çok eski ya da sahte form tokenı).
- [x] Tarayıcı testi: okur beğeniyor ve yorum yazıyor, editör panelde yanıtlıyor, yorum "Yazar" rozetli yanıtla sitede görünüyor; axe yorum formunda da ihlal bulmuyor.
- [ ] GitHub Actions'ta tüm işler yeşil.

---

### H8 · SEO ve keşfedilebilirlik

**Amaç:** Yazıların arama motorlarında ve sosyal medyada doğru, zengin ve güvenilir görünmesi.

**Teknik SEO**
- [x] Her sayfada benzersiz `<title>` ve `<meta name="description">` (yazıda meta alanı yoksa özetten), `<link rel="canonical">`, `<html lang="tr">`. Yazıda `meta_description` yoksa özet kullanılıyor; canonical yazıda `canonical_url` alanı doluysa o, yoksa sayfanın kendi adresi (`base.html` bloğu; ana sayfa, liste, yazar ve sabit sayfa şablonları da tanımlıyor). Önizleme sayfasında canonical yok ve `noindex`.
- [x] Open Graph ve Twitter Card etiketleri; yazı başına 1200×630 OG görseli (H4). Kapak görseli varsa H4'ün sosyal kırpması, yoksa Pillow ile çizilen görsel (aşağıya bakın); `twitter:card=summary_large_image`, geri kalanı için Twitter OG etiketlerine düşüyor.
- [x] JSON-LD yapılandırılmış veri: `WebSite` + `SearchAction`, `Organization`, `BlogPosting` (yazar, yayın/güncelleme tarihi, görsel), `BreadcrumbList`, `Person` (yazar sayfası), `CollectionPage` (kategori). `backend/seo.py`; `<` `>` `&` kaçışlı, yani metin etiketi kapatamaz. Testle: `test_post_page_describes_itself`, `test_home_has_website_and_organization`, `test_category_page_is_a_collection`, `test_author_profile_and_person`.
- [x] `sitemap.xml` (yazılar, kategoriler, etiketler, yazarlar, sabit sayfalar; `lastmod` ile). Yalnızca yayında, `noindex` olmayan ve harici `canonical_url`'si olmayan yazılar; etiketler en az 2 yazıyla. Sitemap index yapılmadı (yazı sayısı küçükken gerekmiyor; 50.000 adrese yaklaşınca eklenir). "Yeni yazı yayınlanınca önbellek yenilenir" ayrı bir geçersiz kılma olarak yok: sitemap her istekte veritabanından üretiliyor, tarayıcı ve CDN en fazla 5 dk tutuyor (`max-age=300`).
- [x] `robots.txt`: `/panel`, `/api`, `/ara` kapalı (ayrıca `/onizleme/` ve `/rastgele`); sitemap adresi bildiriliyor. Staging'de her şey kapalı (`Disallow: /`, ayrıca `X-Robots-Tag: noindex`); yerel ve test ortamları dışarıdan erişilemediği için gerçek kuralları gösteriyor (Lighthouse SEO denetimi bunu bekliyor).
- [x] RSS/Atom akışı (site geneli ve kategori bazında), `<link rel="alternate">` ile duyurulur. RSS 2.0: `/rss.xml` ve `/kategori/{slug}/rss.xml`; Atom yok. Footer'da da "RSS" bağlantısı var.
- [x] 301 yönlendirmeler: `article.html?id=` → `/yazi/{slug}`; slug değişiklikleri; `www` ↔ çıplak alan adı ve HTTP → HTTPS tek bir kanonik adrese. Kanonik adres `PUBLIC_BASE_URL`; yalnızca staging/production'da (`CanonicalHostMiddleware`, `headers.py`), GET/HEAD için 301, diğerleri için 308; `/api/health` hariç. Testle: `test_deployed_sites_answer_on_one_address`. Gerçek bir alan adında, ters vekilin arkasında denenmedi (H10).
- [x] Sayfalamada `?sayfa=1` kanonik olarak sayfasız adrese; boş/aşırı sayfa numarası 404. `?sayfa=1` 301 ile sayfasız adrese gider (`test_first_page_has_one_address`); `?sayfa=` üst sınırı 1000, daha ötesi ya da var olmayan sayfa 404.
- [x] Etiket sayfaları en az 2 yazı içermiyorsa `noindex` (ince içerik). `noindex, follow`; testle: `test_thin_tag_pages_are_noindex`.
- [x] Hızlı yanıt için yayınlanmış sayfalarda kısa süreli önbellek, yayın/düzenlemede geçersiz kılma. Seçilen: `Cache-Control: public, max-age=0, s-maxage=60, stale-while-revalidate=300`; `max-age=0` ile tarayıcı kendi önbelleğini eklemez; `s-maxage=60` yalnızca CDN/ara önbellek içindir (bugün CDN olmadığı için onaylanan yorum hemen görünür; DECISIONS D24). Geçersiz kılma (purge) yok, süre dolunca yenilenir. Önizleme `no-store`. Testle: `test_public_pages_are_briefly_cacheable`. CDN henüz yok (H10), yani bugün yalnızca başlık gönderiliyor. CDN arkasında okur ve editör dahil herkes 60 sn'ye kadar (bayat sunumla 360 sn'ye kadar) eski kopya görebilir; tarayıcı kendi önbelleğini eklemez (`max-age=0`), ama `stale-while-revalidate` destekleyen tarayıcılar bir kez eski kopyayı gösterip arkada yenileyebilir (KNOWN_ISSUES K24).
- [x] Görsel SEO: anlamlı dosya adları (slug'dan), alt metinler, `<figure>`/`<figcaption>`. Dosya adı yüklenen dosyanın adından üretiliyor (`media._name`, slug'a çevrilmiş; yazının slug'ından değil); alt metni olmayan görsel yayını engelliyor (kontrol listesi, H5), yazıdaki görseller `<figure>`/`<figcaption>`.

**İçerik ve güven**
- [x] Yazar sayfası: ad, avatar, kısa biyografi, sosyal bağlantılar, yazıları. Biyografi (300 karakter) ve internet sitesi (yalnızca `https://`) eklendi (migration 0006, panelde "Hesabım", `PATCH /api/v1/auth/profile`); "sosyal bağlantılar" olarak tek bir web sitesi alanı var (`Person.sameAs`), ayrı Instagram/X alanları yok.
- [x] "Son güncelleme" tarihi; kaynakça varsa yazı sonunda. (H6'da yapıldı; `dateModified` JSON-LD'de de var.)
- [ ] Hakkında ve İletişim sayfaları. Panelde sabit sayfa olarak oluşturulabiliyor (`/hakkinda`, `/iletisim`; sitemap'e giriyor), ama içeriği müşteri yazacak; boş sitede henüz yok. Müşteri yazınca kapanır.
- [x] İç bağlantı: benzer yazılar, editörde "ilgili yazı bağla" önerisi. Benzer yazılar H6'dan; editör kenar çubuğunda ortak etiketi çok olan yazılar önce gelecek şekilde öneri (`GET /api/v1/admin/posts/{id}/link-suggestions`; testle: `test_link_suggestions_prefer_shared_tags`).

**Ölçüm** (izin ya da onay değil; ücretsiz araçlar)
- [ ] Google Search Console ve Bing Webmaster: sitenin aramalarda nasıl göründüğünü gösterir. Alan adına bir DNS kaydı eklenerek bağlanır, sitemap gönderilir. Açık: alan adı ve müşteri gerekiyor (§7 soru 1); H10'da.
- [ ] Gizlilik dostu analitik (K11) kurulumu. Açık: müşteri kararı (§7). Okunma sayısı çerezsiz olarak kendi veritabanımızda tutuluyor (`post_views`, "En çok okunanlar" ve pano), ama ziyaretçi/kaynak analitiği değil.

**Kabul kriterleri**
- [ ] Google Zengin Sonuç Testi ve Schema.org doğrulayıcısı yazı, kategori ve yazar sayfalarında hatasız. Bu araçlar herkese açık bir adres ister; yerelde doğrulanamaz, staging'de (H10) denenecek. Yerelde yalnızca JSON-LD'nin içeriği testle denetlendi.
- [ ] Sosyal önizleme (Facebook Sharing Debugger, LinkedIn Post Inspector) doğru başlık, açıklama ve görsel gösteriyor. Aynı nedenle staging'de (H10) denenecek; etiketler ve görsel adresleri testle doğrulandı (`test_post_page_describes_itself`, `test_drawn_share_images`).
- [x] Taslak ya da `noindex` bir sayfa sitemap'te yok (testle: `test_sitemap_lists_only_what_should_be_found`).
- [x] Eski `article.html?id=...` bağlantısı tek adımda 301 ile doğru yazıya gidiyor (testle: `tests/test_site.py::test_old_and_alternative_addresses_redirect`, H6'dan; kimlik, slug ve eski adresler için).
- [x] GitHub Actions'ta tüm işler yeşil (PR #6, 2026-11-29; ilk çalıştırmadaki `robots.txt` ve gitleaks hataları düzeltildi).

---

### H9 · Güvenlik sertleştirme ve gizlilik

**Amaç:** Yayına çıkmadan önce bilinen bir standarda göre doğrulanmış güvenlik ve az ama doğru bir gizlilik metni. Hedef: **OWASP ASVS 4.0 Seviye 2**.

**Uygulama güvenliği**
- [x] CSP sıkılaştırılır: `script-src 'self' 'nonce-…'`; `'unsafe-inline'` kaldırılır (stiller dahil); CDN izinleri kalkar; `img-src 'self' <medya alan adı>`; `upgrade-insecure-requests`. İhlal raporları için `report-to` uç noktası. Hiçbir yerde `'unsafe-inline'` yok (yalnızca geliştirmede açık `/docs` hariç): kategori renkleri her yanıtta yeni nonce taşıyan tek bir `<style>` öğesinde, odak noktaları sabit CSS sınıflarında (`fx-*`/`fy-*`), Tiptap'in eklediği stiller panel CSS'inde. Satır içi betik zaten yoktu; `script-src 'self'` (nonce gereken betik yok). HTTPS'te `upgrade-insecure-requests`. İhlaller `report-uri` + `report-to` ile `/api/csp-report`'a gidiyor (sorgu dizesi olmadan günlüğe yazılıyor, IP başına dakikada 10). Medya bugün aynı alan adında; S3/CDN seçilirse (H10) `img-src`'ye eklenecek. Tarayıcı testleri konsolda herhangi bir CSP ihlalinde başarısız oluyor.
- [x] Diğer başlıklar: HSTS (`preload` adayı), `Cross-Origin-Resource-Policy`, `Permissions-Policy` genişletilir. `TrustedHostMiddleware` ile yalnızca beklenen alan adları. HSTS 1 yıl + `includeSubDomains`, `HSTS_PRELOAD=true` ile `preload`. `Cross-Origin-Resource-Policy: same-origin` (görseller `/media`, `/og`: `cross-origin`, RSS okuyucuları için). `Permissions-Policy` 14 özelliği kapatıyor (YouTube'un kullandıkları hariç). `TrustedHostMiddleware` yerine `CanonicalHostMiddleware` genişletildi: yayındaki sitede kanonik alan adı ve www/çıplak ikizi (+ `REDIRECT_HOSTS`) 301, başka her `Host` 400.
- [x] İstek gövdesi boyut sınırları (JSON 1 MB, yükleme 10 MB); zaman aşımları. FastAPI `max_body_size`: genel 1 MB, yazı kaydı 4 MB (uzun belgeler), yükleme 10 MB + form, CSP raporu 16 KB; aşan istek 413. Zaman aşımları: PostgreSQL `statement_timeout` 15 sn ve işlemde boşta 60 sn, uvicorn keep-alive 5 sn; bağlantı/istek zaman aşımları ters vekilde (H10).
- [x] Hata yanıtları iç ayrıntı sızdırmıyor; üretimde `/docs` ve `/redoc` kapalı ya da yalnızca admin'e açık. 500'ler genel sayfa/JSON; `/docs`, `/redoc`, `/openapi.json` yayındaki sitede kapalı; `Server` başlığı yok. API yanıtları `Cache-Control: no-store` ve `Content-Disposition: attachment`.
- [x] Gizli anahtarlar yalnızca ortam/secret store'da; repoda yok (CI'da gitleaks taraması). Anahtar döndürme prosedürü belgelenir. Gitleaks CI'da; döndürme prosedürü `docs/security/key-rotation.md`.
- [x] TOTP sırları ve diğer hassas alanlar uygulama düzeyinde şifreli (anahtar ortamdan). H2'den beri Fernet ile (anahtar `SECRET_KEY`'den HKDF). Parolalar Argon2id; token'ların yalnızca SHA-256'sı.
- [x] Günlüklerde parola, token, çerez, tam IP ve e-posta yok (maskeleme filtresi ve testi). `backend/logs.py` her kaydı oluşturulurken maskeliyor (uygulama, uvicorn erişim günlüğü, traceback'ler): e-posta `[email]`, IP'nin son bölümü, URL/çerez/JSON/Authorization içindeki token'lar; değerler tek satırda kalıyor (günlük enjeksiyonu). Testler `tests/test_hardening.py`'de. Yerel konsol e-postaları (davet bağlantısı) günlüğe değil stdout'a yazılıyor.
- [x] Denetim kaydı yalnızca eklenebilir (uygulama DB kullanıcısının `UPDATE`/`DELETE` yetkisi yok). H2'den beri (`audit_log` üzerinde UPDATE/DELETE/TRUNCATE yetkisi yok; `test_audit_log_is_append_only_for_the_app`). Her 403 ayrıca günlüğe yazılıyor.

**Tedarik zinciri ve otomatik tarama (CI)**
- [x] `pip-audit` ve `npm audit` (yüksek seviyede başarısız), Dependabot, bağımlılık sürümleri kilitli (`uv.lock` ya da `pip-tools` ile hash'li `requirements.txt`, `package-lock.json`). `requirements.in`/`requirements-dev.in` aralıkları tutuyor; `requirements.txt` ve `requirements-dev.txt` uv ile derlenmiş, her paketi hash'li evrensel kilitler (Python 3.11+, Linux ve Windows). CI kilit dosyası `.in` ile uyuşmazsa başarısız. Dependabot'un uv ile derlenmiş dosyaları güncelleyip güncellemediği ilk çalıştırmada görülecek (KNOWN_ISSUES).
- [x] Statik analiz: Ruff `S` (bandit) kuralları, CodeQL (Python + JS). H1'den beri (`ruff.toml`, `codeql.yml`).
- [x] Konteyner taraması: Trivy (yüksek/kritik açıkta başarısız); imaj sürümleri sabit, root olmayan kullanıcı (mevcut). CI `docker` işi; ayrıca imajın CycloneDX SBOM'u artefakt olarak saklanıyor.
- [ ] OWASP ZAP baseline taraması staging'e karşı. CI'da compose yığınına karşı çalışıyor (ZAP 2.17.0); `scripts/zap_check.py` orta/yüksek bulguda ve gerekçesi kayıtlı olmayan düşük bulguda başarısız. Yerel tarama: yüksek/orta yok, 3 düşük gerekçeli (`docs/security/zap.md`). Staging'e karşı tarama staging kurulunca (H10).

**Manuel doğrulama**
- [x] ASVS L2 kontrol listesi madde madde doldurulur (`docs/security/asvs.md`); her maddenin karşılığı (kod, test, ayar) yazılır. `docs/security/asvs.md`: 259 maddenin 192'si tamam, 27'si kısmi ya da müşterinin kabul etmesi gereken sapma, 11'i yayına almada (H10), 29'u geçersiz.
- [x] Tehdit modeli (`docs/security/threat-model.md`): varlıklar, aktörler, güven sınırları, STRIDE tablosu. Kabul edilen riskler tablosu müşteriyle konuşulacak.
- [x] Elle sızma testi turu: yetki atlatma (IDOR), CSRF, XSS (yorum, profil, yazı), açık yönlendirme, dosya yükleme, hız sınırı atlatma, oturum yönetimi. `tests/test_pentest.py`: profil ve yorumda saklanan XSS, href dışına kaçma, `javascript:` bağlantı, sahte `X-Forwarded-For` ile hız sınırı atlatma, açık yönlendirme, `Host` başlığıyla e-posta bağlantısı zehirleme. IDOR, CSRF, dosya yükleme ve oturum testleri önceki hedeflerden (`test_team`, `test_auth`, `test_media`). Yeni açık bulunmadı.
- [x] `/.well-known/security.txt` (RFC 9116) ve sorumlu bildirim politikası. `SECURITY_CONTACT` ayarlanınca sunuluyor (Contact, Expires 6 ay, Canonical, Preferred-Languages, Policy); politika `/guvenlik` sayfası taslağı.

**Gizlilik** (okur hesabı olmadığı için yük hafif)
- [x] Okurlar hakkında saklanan veri: yorumda yazdıkları takma ad ve metin, beğeni için anonim bir hash. E-posta, IP ve çerez yok. Hız sınırı için IP'ler yalnızca Redis'te birkaç saat tutulur. Kodla doğrulandı ve `/gizlilik` taslağına yazıldı: hız sınırı anahtarları IP'nin anahtarlı hash'i, en fazla 24 saat.
- [x] Tek bir `/gizlilik` sayfası: ne toplanıyor, ne toplanmıyor, hangi hizmetler kullanılıyor (barındırma, Turnstile, analitik), yorum silme talebi nasıl yapılır. Taslağını biz hazırlarız. Taslak: `python -m backend.cli add-default-pages` (eksik sayfaları ekler, düzenleneni ezmez). Müşteri barındırma sağlayıcısını ve İletişim sayfasını ekleyip onaylamalı.
- [x] `/yorum-kurallari` sayfası (hakaret, reklam, kişisel bilgi paylaşımı yasak; ekip onaylamadan yayınlanmaz). Aynı komutla taslak; yorum formunun yanında bağlantısı var.
- [x] Çerez onay bandı gerekmiyor: okurlara çerez yazılmıyor, ekip oturum çerezi zorunlu çerez sayılıyor, analitik çerezsiz. İleride okurlara zorunlu olmayan bir çerez eklenirse (ör. Google Analytics) bu yeniden değerlendirilir. Playwright testi: gezinen, beğenen ve yorum yazan okurun tarayıcısında çerez yok (`tests/e2e/test_interaction.py`).
- [x] Otomatik temizlik: süresi dolmuş oturumlar ve token'lar, reddedilen ve spam yorumlar (ör. 30 gün sonra). Worker saatte bir, çalışmayı bırakmasının üzerinden 7 gün geçen oturumları ve e-posta bağlantılarını siliyor (`backend/cleanup.py`). Reddedilen yorumlar zaten anında siliniyor, spam durumu yok; temizlenecek yorum kalmıyor.

**Kabul kriterleri**
- Mozilla Observatory A+, securityheaders.com A+, SSL Labs A+ (üretim alan adında).
- ZAP baseline taramasında yüksek ya da orta seviyede bulgu yok; düşük seviyeli bulgular gerekçesiyle kayıtlı.
- `pip-audit`, `npm audit`, Trivy ve CodeQL temiz ya da her istisna gerekçeli ve süreli.
- ASVS L2 listesinde "uygulanmadı" maddesi kalmadı ya da her biri müşteriyle konuşulup kabul edildi.
- Gizlilik ve yorum kuralları sayfaları yayında ve footer'dan erişilebilir.
- Bir okur sayfası ziyaret edildiğinde sitemiz tarayıcıya hiçbir çerez yazmıyor (Playwright testiyle).

**Kabul durumu (2026-11-29):** çerez testi ✓; ZAP yerelde ✓ (staging'de tekrar); pip-audit, npm audit, Trivy, CodeQL CI'da (H9 dalı push edilince görülecek); ASVS'deki ⚠️ maddeler ve tehdit modelindeki kabul edilen riskler müşteriyle konuşulacak; gizlilik ve yorum kuralları taslakları hazır, footer'da çıkıyor, müşteri onayı ve yayın bekliyor; Observatory, securityheaders.com ve SSL Labs üretim alan adı gerektiriyor (H10).
- [x] GitHub Actions'ta tüm işler yeşil (PR #7, 2026-11-29).

---

### H10 · Operasyon ve yayına alma

**Amaç:** Sitenin üretimde güvenilir çalışması; bir sorun olduğunda fark edilip hızla geri dönülebilmesi.

- [ ] Üretim ortamı (K12): üretim Compose dosyası (yerel varsayılan parolalar olmadan), Caddy ile otomatik TLS, HTTP/2–3, gzip/zstd sıkıştırma; statik ve medya için uzun önbellek.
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

- [ ] Türkçe kullanım kılavuzu (`docs/kullanim-kilavuzu.md`, ekran görüntüleriyle): yazı yazma, görsel ekleme, önizleme, zamanlama, öne çıkarma, yorum moderasyonu, ekibe yazar davet etme, 2FA kurulumu.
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
    H2 --> H7[H7 Beğeni ve yorum]
    H6 --> H7
    H6 --> H8[H8 SEO]
    H5 --> H9[H9 Güvenlik ve gizlilik]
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
3. **Yazarlar:** tek kişi mi yazacak, ileride ekip olacak mı? (Tek kişiyse rol ekranları sade tutulur.)
4. **Yorum moderasyonu:** tüm yorumların yayından önce onaylanması müşteriye uyar mı? Yeni yorum bildirimi anında mı, günlük özet mi gelsin?
5. **Analitik:** çerezsiz, kendi sunucumuzda bir analitik yeterli mi? Google Analytics şart mı? (Şartsa çerez onay bandı gerekir.)
6. **Tasarım:** karakter çizimleri ve renkler aynen kalsın mı? Karanlık mod istenir mi? Logo değişecek mi?
7. **İçerik:** mevcut 8 örnek yazı kalacak mı? Taşınacak başka bir kaynak var mı (Instagram gönderileri, Word dosyaları)?
8. **Sosyal medya:** hangi hesaplar footer'da ve yazar profilinde gösterilecek?
9. **Gelecek:** okur hesabı, bülten, reklam ya da ücretli içerik gibi bir plan var mı? (Şimdi kapsam dışı ama mimariyi etkileyebilir.)

**Karara bağlananlar:** Okur hesabı yok; beğeni ve yorum hesapsız, yorumlar ön moderasyonlu. Uzman onayı süreci yok; yazılar yazarın kendi okumalarına dayanan paylaşımlar. Bülten şimdilik yok.

---

## 8. Riskler

| Risk | Etki | Önlem |
|---|---|---|
| Kapsam büyümesi (her hedefe "bir şey daha") | Teslim gecikir | Hedeflerin kabul kriterleri sabit; yeni istekler bölüm 9'a yazılır ve ayrıca konuşulur. |
| Hesapsız yorumlarda spam ve hakaret | Moderasyon yükü, itibar | Ön moderasyon (onaysız yorum hiç yayınlanmaz), bot koruması, hız sınırı, küfür listesiyle işaretleme. Yük artarsa okur hesabı yeniden değerlendirilir. |
| Beğeni sayısının şişirilmesi | Yanıltıcı "en beğenilen" listesi | Tarayıcı başına bir beğeni, IP bazlı hız sınırı, panelde anormal artış uyarısı. Beğeni bir etkileşim göstergesi, kesin bir ölçü değil. |
| Okurun yorumda kişisel bilgi paylaşması | Okurun zarar görmesi | Formdaki kısa not, ön moderasyonda ayıklama, silme talebi yolu. |
| Tek sunucu, tek arıza noktası | Kesinti | Günlük yedek, provası yapılmış geri yükleme, uptime uyarısı. Ölçek gerektirirse yönetilen Postgres'e geçiş kolay (yalnızca `DATABASE_URL`). |
| Ekip hesabının ele geçirilmesi | İçerik tahrifatı | Zorunlu 2FA, denetim kaydı, revizyonlardan geri alma, oturum iptali. |
| Editörün (Tiptap) ürettiği içeriğin uzun vadede biçim değiştirmesi | Eski yazıların bozulması | JSON şeması sürümlü; HTML sunucuda yeniden üretilebilir (`reindex` komutu). |
| Müşteri hesap ve anahtarlarının bizde kalması | Bağımlılık, güven sorunu | Tüm hesaplar baştan müşteri adına (H0), teslim tutanağı (H11). |

---

## 9. Kapsam dışı (şimdilik)

Bunlar istenirse ayrı hedef olarak eklenir; mimari bunları engellemez.

- Okur hesapları (giriş yaparak beğeni ve yorum, kaydettiklerim, yanıt bildirimleri). Eklenirse kayıt, e-posta doğrulama, KVKK aydınlatma metni ve hesap silme gerekir; veri modeli `comments` ve `likes` tablolarına `user_id` eklenerek genişletilebilir.
- E-posta bülteni (eklenirse çift onaylı abonelik ve rıza kaydı gerekir)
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
