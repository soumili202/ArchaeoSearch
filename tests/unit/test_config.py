import pytest

from app.config import database_url


def test_database_url_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://localhost/example")

    assert database_url() == "postgresql+psycopg://localhost/example"


@pytest.mark.parametrize("value", [None, "", " "])
def test_missing_database_url_is_an_error(
    monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    if value is not None:
        monkeypatch.setenv("DATABASE_URL", value)

    with pytest.raises(RuntimeError, match="DATABASE_URL is not set"):
        database_url()
