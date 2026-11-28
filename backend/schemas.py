"""Request and response models."""

import datetime as dt
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from .passwords import MAX_LENGTH as MAX_PASSWORD_LENGTH
from .permissions import Role, UserStatus

# PostgreSQL text cannot hold NUL characters; reject them as invalid input (422)
# instead of letting the database driver fail the request (500).
NO_NUL = r"^[^\x00]*$"


def _has_nul(value: Any) -> bool:
    if isinstance(value, str):
        return "\x00" in value
    if isinstance(value, dict):
        return any(_has_nul(k) or _has_nul(v) for k, v in value.items())
    if isinstance(value, list | tuple):
        return any(_has_nul(v) for v in value)
    if isinstance(value, BaseModel):
        return any(_has_nul(v) for v in value.__dict__.values())
    return False


class Input(BaseModel):
    """Base for request bodies."""

    @field_validator("*", mode="after")
    @classmethod
    def _no_nul(cls, value):
        # Nested too: JSON documents and lists end up in PostgreSQL as well.
        if _has_nul(value):
            raise ValueError("must not contain NUL characters")
        return value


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
    bio: str = ""
    website: str = ""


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


class ProfileUpdate(Input):
    """What a team member may change about themselves; shown on their public author page."""

    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    bio: str | None = Field(default=None, max_length=300)
    website: str | None = Field(default=None, max_length=300)

    @field_validator("website")
    @classmethod
    def _https(cls, value: str | None) -> str | None:
        if value and not value.startswith("https://"):
            raise ValueError("must be an https URL")
        return value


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
