"""Request and response models."""

import datetime as dt
import re
from datetime import date as Date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field, field_validator, model_validator

from .categories import CATEGORY_SLUGS, DEFAULT_CATEGORY
from .passwords import MAX_LENGTH as MAX_PASSWORD_LENGTH
from .permissions import Role, UserStatus


def _check_image_url(value: str | None) -> str | None:
    if value and not value.startswith(("https://", "http://", "/")):
        raise ValueError("image_url must be an http(s) URL or a site-relative path")
    return value


def _check_category(value: str | None) -> str | None:
    if value is not None and value not in CATEGORY_SLUGS:
        raise ValueError(f"unknown category, expected one of: {', '.join(sorted(CATEGORY_SLUGS))}")
    return value


_TAG_RE = re.compile(r"<[^>]+>")

# PostgreSQL text cannot hold NUL characters; reject them as invalid input (422)
# instead of letting the database driver fail the request (500).
NO_NUL = r"^[^\x00]*$"


class Input(BaseModel):
    """Base for request bodies."""

    @field_validator("*", mode="after")
    @classmethod
    def _no_nul(cls, value):
        if isinstance(value, str) and "\x00" in value:
            raise ValueError("must not contain NUL characters")
        return value


class ArticleCreate(Input):
    title: str = Field(min_length=1, max_length=200)
    author: str | None = Field(default=None, max_length=100)  # defaults to the signed-in member's name
    date: Date | None = None
    summary: str = Field(default="", max_length=500)
    content: str = ""
    image_url: str = Field(default="", max_length=500)
    slug: str | None = Field(default=None, max_length=200)
    category: str = DEFAULT_CATEGORY

    _image = field_validator("image_url")(_check_image_url)
    _category = field_validator("category")(_check_category)


class ArticleUpdate(Input):
    """Partial update: only the fields that are sent are changed."""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    author: str | None = Field(default=None, max_length=100)
    date: Date | None = None
    summary: str | None = Field(default=None, max_length=500)
    content: str | None = None
    image_url: str | None = Field(default=None, max_length=500)
    slug: str | None = Field(default=None, max_length=200)
    category: str | None = None

    _image = field_validator("image_url")(_check_image_url)
    _category = field_validator("category")(_check_category)


class ArticleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    title: str
    author: str
    date: Date
    summary: str
    content: str
    image_url: str
    category: str

    @computed_field  # type: ignore[prop-decorator]  # pydantic documents this pattern
    @property
    def reading_minutes(self) -> int:
        """Estimated reading time at ~200 words per minute, at least one minute."""
        words = len(_TAG_RE.sub(" ", self.content).split())
        return max(1, round(words / 200))


class CategoryOut(BaseModel):
    slug: str
    name: str
    description: str
    count: int


# --- Team accounts --------------------------------------------------------

Password = Annotated[str, Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)]
SixDigits = Annotated[str, Field(min_length=6, max_length=8)]


class LoginRequest(Input):
    email: EmailStr
    password: Password
    remember: bool = False


class SecondFactorRequest(Input):
    ticket: str = Field(min_length=20, max_length=100)
    code: SixDigits | None = None
    recovery_code: str | None = Field(default=None, min_length=16, max_length=24)

    @model_validator(mode="after")
    def _exactly_one(self) -> "SecondFactorRequest":
        if (self.code is None) == (self.recovery_code is None):
            raise ValueError("send either code or recovery_code")
        return self


class TokenRequest(Input):
    token: str = Field(min_length=20, max_length=100)


class AcceptInviteRequest(TokenRequest):
    password: Password


class ResetRequest(Input):
    email: EmailStr


class ResetConfirmRequest(TokenRequest):
    new_password: Password


class ChangePasswordRequest(Input):
    current_password: Password
    new_password: Password


class CodeRequest(Input):
    code: SixDigits


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    username: str
    display_name: str
    role: Role
    status: UserStatus
    totp_enabled: bool
    created_at: dt.datetime
    last_login_at: dt.datetime | None


class SessionState(BaseModel):
    """What the panel needs after signing in or on page load."""

    status: Literal["ok", "mfa_setup_required"]
    user: UserOut
    csrf_token: str


class MfaChallenge(BaseModel):
    status: Literal["mfa_required"] = "mfa_required"
    ticket: str
    expires_in: int


class TotpSetup(BaseModel):
    secret: str
    otpauth_uri: str


class RecoveryCodes(BaseModel):
    recovery_codes: list[str]
    session: SessionState


class SessionOut(BaseModel):
    id: int
    current: bool
    user_agent: str
    created_at: dt.datetime
    last_seen_at: dt.datetime
    expires_at: dt.datetime


_USERNAME = r"^[a-z0-9](?:[a-z0-9-]{1,28}[a-z0-9])$"


class InviteRequest(Input):
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=100)
    role: Role
    username: str | None = Field(default=None, pattern=_USERNAME)


class UserUpdate(Input):
    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    role: Role | None = None
    status: Literal[UserStatus.ACTIVE, UserStatus.SUSPENDED] | None = None


class AuditEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: dt.datetime
    actor_id: int | None
    action: str
    target_type: str | None
    target_id: int | None
    details: dict[str, Any]


class Message(BaseModel):
    detail: str
