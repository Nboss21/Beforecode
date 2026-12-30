from datetime import datetime
from functools import lru_cache
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

_COMMON_PASSWORDS_PATH = Path(__file__).with_name("common_passwords.txt")


@lru_cache(maxsize=1)
def load_common_passwords() -> frozenset[str]:
    """Load the bundled common-password blocklist into memory."""
    lines = _COMMON_PASSWORDS_PATH.read_text(encoding="utf-8").splitlines()
    return frozenset(line.strip().lower() for line in lines if line.strip())


def _validate_password_policy(value: str) -> str:
    if len(value) < 10:
        raise ValueError("Password must be at least 10 characters")
    if value.lower() in load_common_passwords():
        raise ValueError("Password is too common")
    return value


def _strip_required_name(value: str) -> str:
    cleaned = value.strip()
    if len(cleaned) < 2 or len(cleaned) > 100:
        raise ValueError("Full name must be between 2 and 100 characters")
    return cleaned


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=10)

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, v: str) -> str:
        return _strip_required_name(v)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        return _validate_password_policy(v)


class VerifyEmailIn(BaseModel):
    token: str = Field(min_length=1)

    @field_validator("token")
    @classmethod
    def validate_token(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Token is required")
        return cleaned


class ResendVerificationIn(BaseModel):
    email: EmailStr


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)


class ChangePasswordIn(BaseModel):
    old_password: str = Field(min_length=1)
    new_password: str = Field(min_length=10)

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        return _validate_password_policy(v)


class ProfileUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=2, max_length=100)
    department: str | None = None
    academic_year: int | None = None
    skills: list[str] | None = None
    interests: list[str] | None = None

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _strip_required_name(v)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = 900


class UserOut(BaseModel):
    id: UUID
    email: str
    full_name: str
    department: str | None
    academic_year: int | None
    skills: list[str]
    interests: list[str]
    affiliation_status: str
    email_verified_at: datetime | None
    roles: list[str]
    created_at: datetime
