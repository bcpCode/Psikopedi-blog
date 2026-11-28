"""Site-wide settings edited in the panel. Each key has a fixed shape."""

from pydantic import BaseModel, EmailStr, Field, field_validator

from .schemas import Input


def _site_url(value: str) -> str:
    if value and not (value.startswith("https://") or (value.startswith("/") and not value.startswith("//"))):
        raise ValueError("must be an https URL or a site path")
    return value


class Announcement(Input):
    active: bool = False
    text: str = Field(default="", max_length=200)
    link: str = Field(default="", max_length=300)

    _link = field_validator("link")(_site_url)


class MenuLink(Input):
    label: str = Field(min_length=1, max_length=40)
    url: str = Field(min_length=1, max_length=300)

    _url = field_validator("url")(_site_url)


class SocialLinks(Input):
    instagram: str = Field(default="", max_length=300)
    x: str = Field(default="", max_length=300)
    youtube: str = Field(default="", max_length=300)
    linkedin: str = Field(default="", max_length=300)
    spotify: str = Field(default="", max_length=300)

    @field_validator("*")
    @classmethod
    def _https(cls, value: str) -> str:
        if value and not value.startswith("https://"):
            raise ValueError("must be an https URL")
        return value


class Identity(Input):
    title: str = Field(default="Psikopedi", min_length=1, max_length=60)
    tagline: str = Field(default="psikoloji / ilişkiler / gelişim", max_length=120)
    description: str = Field(
        default="Psikoloji ve yaşam üzerine samimi, kısa yazılar: kaygı, ilişkiler, uyku, farkındalık ve kişisel gelişim.",
        max_length=300,
    )
    contact_email: EmailStr | None = None


class Menu(Input):
    links: list[MenuLink] = Field(default_factory=list, max_length=10)


class Comments(Input):
    # Posts older than this many days take no new comments (0: never close).
    close_after_days: int = Field(default=0, ge=0, le=3650)


SETTINGS: dict[str, type[BaseModel]] = {
    "identity": Identity,
    "announcement": Announcement,
    "social": SocialLinks,
    "menu": Menu,
    "comments": Comments,
}


def defaults() -> dict[str, dict]:
    return {key: model().model_dump(mode="json") for key, model in SETTINGS.items()}
