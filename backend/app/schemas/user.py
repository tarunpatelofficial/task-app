import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

PASSWORD_RULES = (
    "Password must have at least 8 characters, including one uppercase letter, "
    "one lowercase letter and one special character"
)


def validate_password_strength(password: str) -> str:
    """8+ chars with an uppercase letter, a lowercase letter and a special character
    (anything that is not a letter, digit or whitespace). Length is checked by the Field."""
    ok = (
        re.search(r"[A-Z]", password)
        and re.search(r"[a-z]", password)
        and re.search(r"[^A-Za-z0-9\s]", password)
    )
    if not ok:
        raise ValueError(PASSWORD_RULES)
    return password


class UserCreate(BaseModel):
    email: EmailStr
    username: str = Field(min_length=3, max_length=50, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def _strong_password(cls, v: str) -> str:
        return validate_password_strength(v)


class UserUpdate(BaseModel):
    email: EmailStr | None = None
    username: str | None = Field(default=None, min_length=3, max_length=50, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str | None = Field(default=None, min_length=8, max_length=128)
    # required whenever `password` is sent; ignored otherwise
    current_password: str | None = Field(default=None, max_length=128)

    @field_validator("password")
    @classmethod
    def _strong_password(cls, v: str | None) -> str | None:
        return None if v is None else validate_password_strength(v)

    @model_validator(mode="after")
    def _current_password_needed(self) -> "UserUpdate":
        if self.password and not self.current_password:
            raise ValueError("Current password is required to set a new password")
        return self


class UserPublic(BaseModel):
    """What other users may see about someone: no email, no account flags."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str


class UserRead(BaseModel):
    """The account owner's own view of themselves (includes the email)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    username: str
    is_active: bool
    created_at: datetime
