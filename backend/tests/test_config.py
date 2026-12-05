"""Secret key guard: production refuses weak keys, development only warns."""
import logging

import pytest
from pydantic import ValidationError

from app.core.config import Settings, secret_key_problem

GOOD_KEY = "9f2c4e7a1b8d3f60" * 4  # 64 characters
EXAMPLE_KEY = "change-me-use-openssl-rand-hex-32"  # the value in backend/.env.example (34 characters)


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in ("ENVIRONMENT", "SECRET_KEY"):
        monkeypatch.delenv(name, raising=False)


def make(**kwargs) -> Settings:
    return Settings(_env_file=None, **kwargs)  # ignore any real backend/.env


@pytest.mark.parametrize(
    "key",
    ["dev-only-change-me", EXAMPLE_KEY, "CHANGE-ME-" + "x" * 40, "secret", "changeme", "short", "x" * 31, ""],
)
def test_production_refuses_weak_or_placeholder_keys(key):
    with pytest.raises(ValidationError) as exc:
        make(environment="production", secret_key=key)
    assert "SECRET_KEY" in str(exc.value) and "secrets.token_hex(32)" in str(exc.value)


def test_production_refuses_the_built_in_default():
    with pytest.raises(ValidationError):
        make(environment="production")  # no key given at all


def test_production_accepts_a_strong_key():
    assert make(environment="production", secret_key=GOOD_KEY).secret_key == GOOD_KEY
    assert make(environment="production", secret_key="a" * 32).environment == "production"  # exactly the minimum


def test_development_starts_with_a_weak_key_but_warns(caplog):
    with caplog.at_level(logging.WARNING, logger="app.core.config"):
        s = make(environment="development")
    assert s.secret_key == "dev-only-change-me"
    assert "SECRET_KEY is not safe" in caplog.text


def test_development_is_the_default_environment(caplog):
    with caplog.at_level(logging.WARNING, logger="app.core.config"):
        assert make().environment == "development"


def test_development_with_a_strong_key_is_silent(caplog):
    with caplog.at_level(logging.WARNING, logger="app.core.config"):
        make(environment="development", secret_key=GOOD_KEY)
    assert caplog.text == ""


def test_a_typo_in_environment_is_an_error_not_a_silent_downgrade():
    with pytest.raises(ValidationError):
        make(environment="prod", secret_key=GOOD_KEY)  # would otherwise skip the production check unnoticed


def test_environment_variables_are_honoured(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("SECRET_KEY", "dev-only-change-me")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
    monkeypatch.setenv("SECRET_KEY", GOOD_KEY)
    assert Settings(_env_file=None).environment == "production"


def test_secret_key_problem_messages():
    assert secret_key_problem(GOOD_KEY) is None
    assert "placeholder" in secret_key_problem("dev-only-change-me")
    assert "shorter than 32" in secret_key_problem("x" * 10)
