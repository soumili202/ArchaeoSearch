"""The website. Pages are static files, and their scripts call the public API."""

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

WEB = Path(__file__).parents[1] / "web"

# Scripts and styles only from this site, and pictures only from known museums.
_HEADERS = {
    "Content-Security-Policy": "; ".join(
        [
            "default-src 'self'",
            "img-src 'self' https://images.metmuseum.org https://images2.metmuseum.org",
            "base-uri 'none'",
            "form-action 'self'",
            "frame-ancestors 'none'",
            "object-src 'none'",
        ]
    ),
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Content-Type-Options": "nosniff",
}

router = APIRouter(include_in_schema=False)


def _page(name: str, title: str) -> HTMLResponse:
    layout = (WEB / "layout.html").read_text("utf-8")
    content = (WEB / "pages" / f"{name}.html").read_text("utf-8")
    html = (
        layout.replace("{{title}}", title)
        .replace("{{page}}", name)
        .replace("{{content}}", content)
    )
    return HTMLResponse(html, headers=_HEADERS)


@router.get("/")
def home() -> HTMLResponse:
    return _page("home", "ArchaeoSearch")


@router.get("/search")
def search() -> HTMLResponse:
    return _page("search", "Search | ArchaeoSearch")


@router.get("/artifacts/{artifact_id}")
def artifact(artifact_id: str) -> HTMLResponse:
    # The script reads the ID from the address and asks the API for the record.
    return _page("artifact", "Artefact | ArchaeoSearch")


@router.get("/about")
def about() -> HTMLResponse:
    return _page("about", "About | ArchaeoSearch")
