"""The five categories the site starts with.

Categories live in the `categories` table and are edited in the panel; this
list seeds an empty database (migration 0003, tests). Colors are the pastel
card colors of the comic theme; each category uses the illustration of the
same name.
"""

from dataclasses import asdict, dataclass

from sqlalchemy import Connection, text


@dataclass(frozen=True)
class DefaultCategory:
    slug: str
    name: str
    description: str
    color: str
    sort_order: int

    @property
    def illustration(self) -> str:
        return self.slug


DEFAULT_CATEGORIES: tuple[DefaultCategory, ...] = (
    DefaultCategory("kaygi-ve-stres", "Kaygı & Stres", "Kaygıyı anlamak ve stresle baş etmek", "#dfe7ff", 1),
    DefaultCategory("kisisel-gelisim", "Kişisel Gelişim", "Alışkanlıklar, motivasyon ve hedefler", "#d8f5b4", 2),
    DefaultCategory("iliskiler", "İlişkiler", "Aile, arkadaşlık ve partner ilişkileri", "#ffd6e0", 3),
    DefaultCategory("uyku-ve-beden", "Uyku & Beden", "Zihin ile beden arasındaki bağ", "#fff0a8", 4),
    DefaultCategory("farkindalik", "Farkındalık", "Şimdiki ana dönmek ve öz şefkat", "#e6dcff", 5),
)
# Where imported articles with an unknown category end up.
FALLBACK_CATEGORY = "kisisel-gelisim"


def insert_default_categories(conn: Connection) -> None:
    """Add any missing default category (by slug); existing rows are left as they are."""
    for category in DEFAULT_CATEGORIES:
        conn.execute(
            text(
                "INSERT INTO categories (slug, name, description, color, illustration, sort_order) "
                "VALUES (:slug, :name, :description, :color, :illustration, :sort_order) "
                "ON CONFLICT (slug) DO NOTHING"
            ),
            {**asdict(category), "illustration": category.illustration},
        )
