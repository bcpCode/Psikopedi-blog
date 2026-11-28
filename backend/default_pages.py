"""Drafts of the pages every deployment needs: privacy, comment rules, reporting a security problem.

`python -m backend.cli add-default-pages` creates the ones that do not exist
yet (it never overwrites an edited page). The team reviews and edits them in
the panel (Sayfalar) before launch: the texts describe what this code does
(PLAN.md H9, DECISIONS.md D2); the client may name the hosting provider
and must add an İletişim page, which the privacy page refers to.
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .content import render_document
from .models import Page

Block = tuple[str, str | list[str]]  # ("h2" | "p", text) or ("ul", [items])


def _doc(blocks: list[Block]) -> dict[str, Any]:
    def text(value: str) -> list[dict[str, Any]]:
        return [{"type": "text", "text": value}]

    content: list[dict[str, Any]] = []
    for kind, value in blocks:
        if isinstance(value, list):
            items = [{"type": "listItem", "content": [{"type": "paragraph", "content": text(i)}]} for i in value]
            content.append({"type": "bulletList", "content": items})
        elif kind == "h2":
            content.append({"type": "heading", "attrs": {"level": 2}, "content": text(value)})
        else:
            content.append({"type": "paragraph", "content": text(value)})
    return {"type": "doc", "content": content}


PRIVACY: list[Block] = [
    (
        "p",
        "Bu sayfa, Psikopedi'yi okurken hakkında neyin kaydedildiğini ve neyin kaydedilmediğini anlatır. Kısaca: okurlardan hesap, e-posta adresi ya da çerez istemiyoruz.",
    ),
    ("h2", "Kaydetmediklerimiz"),
    (
        "ul",
        [
            "Okur hesabı yok; adın, e-posta adresin ya da telefonun bize gelmez.",
            "Tarayıcına çerez yazmıyoruz. Reklam, takip ya da üçüncü taraf analitik aracı kullanmıyoruz.",
            "IP adresini veritabanımızda saklamıyoruz.",
        ],
    ),
    ("h2", "Kaydettiklerimiz"),
    (
        "ul",
        [
            "Yorum yazarsan: yazdığın takma ad ve yorum metni. Yorumlar ekip onaylamadan yayınlanmaz.",
            "Bir yazıyı beğenirsen: tarayıcının yerel deposunda (localStorage) rastgele bir kimlik tutulur; sunucuya yalnızca bu kimliğin geri çevrilemez bir özeti gider. Aynı yazıyı iki kez beğenmeni engellemek için kullanılır.",
            "Okunma sayıları: yazının hangi gün kaç kez okunduğu. Kimin okuduğu kaydedilmez.",
            "Kötüye kullanımı (spam, aşırı istek) önlemek için IP adresinden türetilen geri çevrilemez bir değer, en fazla 24 saat boyunca geçici bellekte tutulur ve sonra kendiliğinden silinir.",
            "Sunucu kayıtları: hataları bulmak için tutulan kayıtlarda e-posta adresleri ve IP adreslerinin son bölümü gizlenir.",
        ],
    ),
    ("h2", "Kullandığımız hizmetler"),
    (
        "ul",
        [
            "Barındırma: site, bir barındırma sağlayıcısının sunucularında çalışır; sunucu kayıtları orada tutulur.",
            "Cloudflare Turnstile: yorum formunu robotlardan korumak için, yalnızca yorum yazmaya başladığında yüklenir. Cloudflare bu sırada tarayıcı bilgilerini ve IP adresini işler.",
            "YouTube: yazılardaki videolar, sen oynat düğmesine basana kadar yüklenmez; basınca YouTube'un gizlilik odaklı adresinden (youtube-nocookie.com) açılır.",
            "Yazı tipleri ve diğer dosyalar kendi sunucumuzdan gelir; başka bir siteye istek gönderilmez.",
        ],
    ),
    ("h2", "Yorumunu sildirmek"),
    (
        "p",
        "Yazdığın bir yorumun silinmesini istersen, yorumun bulunduğu yazıyı ve takma adını İletişim sayfasındaki adrese yazman yeterli. Kimlik ya da e-posta doğrulaması istemeyiz; talebini en kısa sürede yerine getiririz.",
    ),
    ("h2", "Ekip için"),
    (
        "p",
        "Yazı ekibinin yönetim paneline girişi için zorunlu bir oturum çerezi kullanılır. Bu çerez okurlara hiçbir zaman yazılmaz.",
    ),
    ("p", "Bu metin değişirse güncel hâli bu sayfada yayınlanır."),
]

COMMENT_RULES: list[Block] = [
    (
        "p",
        "Yorumlar, yazılar hakkında düşüncelerini ve deneyimlerini paylaşabileceğin bir alan. Herkesin rahat hissetmesi için birkaç kuralımız var.",
    ),
    ("h2", "Kurallar"),
    (
        "ul",
        [
            "Saygılı ol: hakaret, aşağılama, nefret söylemi ve kişisel saldırı içeren yorumlar yayınlanmaz.",
            "Kişisel bilgi paylaşma: kendine ya da başkasına ait telefon, adres, e-posta veya sağlık bilgisi içeren yorumlar yayınlanmaz.",
            "Reklam ve spam yok: tanıtım, bağlantı yığını ya da konu dışı mesajlar yayınlanmaz.",
            "Tanı ve tedavi önerisi yok: yazılar bilgi amaçlıdır; kimseye ilaç ya da tedavi önermeyin.",
        ],
    ),
    ("h2", "Onay"),
    (
        "p",
        "Her yorum yayınlanmadan önce ekibimiz tarafından okunur. Kurallara uymayan yorumlar yayınlanmaz ve silinir. Onay birkaç gün sürebilir.",
    ),
    ("h2", "Zor bir dönemden geçiyorsan"),
    (
        "p",
        "Kendine ya da başkasına zarar verme düşüncen varsa lütfen yorum yazmak yerine hemen 112 Acil Çağrı Merkezi'ni ara ya da en yakın sağlık kuruluşuna başvur.",
    ),
]

SECURITY_POLICY: list[Block] = [
    ("p", "Sitemizde bir güvenlik açığı bulduysan bize haber verdiğin için teşekkür ederiz."),
    ("h2", "Nasıl bildirilir"),
    (
        "p",
        "Bulduğun açığı, nasıl tekrarlanabileceğini ve etkisini /.well-known/security.txt dosyasındaki iletişim adresine yaz. Birkaç iş günü içinde dönüş yaparız.",
    ),
    ("h2", "Lütfen"),
    (
        "ul",
        [
            "Başkalarının verisine erişme, veriyi değiştirme ya da silme.",
            "Hizmeti yavaşlatacak ya da durduracak testler (yük, DoS) yapma.",
            "Açığı biz düzeltene kadar kamuya açıklama.",
        ],
    ),
    ("p", "Bu kurallara uyarak iyi niyetle yapılan çalışmalar için hukuki yola başvurmayız."),
]

DEFAULT_PAGES: dict[str, tuple[str, str, list[Block]]] = {
    "gizlilik": ("Gizlilik", "Psikopedi'de okurlar hakkında ne kaydediliyor, ne kaydedilmiyor.", PRIVACY),
    "yorum-kurallari": ("Yorum kuralları", "Yorumların onaylanması ve yayınlanma kuralları.", COMMENT_RULES),
    "guvenlik": (
        "Güvenlik açığı bildirimi",
        "Sitede bulduğun bir güvenlik açığını bize nasıl bildirirsin.",
        SECURITY_POLICY,
    ),
}


def add_missing(db: Session) -> list[str]:
    """Create the default pages that do not exist yet; returns the slugs created."""
    existing = set(db.scalars(select(Page.slug).where(Page.slug.in_(DEFAULT_PAGES))))
    created = []
    for slug, (title, description, blocks) in DEFAULT_PAGES.items():
        if slug in existing:
            continue
        doc = _doc(blocks)
        db.add(
            Page(
                slug=slug,
                title=title,
                meta_description=description,
                content_json=doc,
                content_html=render_document(doc).html,
            )
        )
        created.append(slug)
    return created
