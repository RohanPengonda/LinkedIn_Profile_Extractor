from pathlib import Path
from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter()
TEMPLATE_PATH = Path(__file__).parent.parent / "templates" / "index.html"


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
async def serve_ui() -> HTMLResponse:
    """Serves the interactive LinkedIn Profile Extractor Web UI at GET /."""
    if TEMPLATE_PATH.exists():
        html_content = TEMPLATE_PATH.read_text(encoding="utf-8")
        return HTMLResponse(content=html_content, status_code=200)

    return HTMLResponse(
        content="<h1>LinkedIn Voyager API Service</h1><p>UI template not found.</p>",
        status_code=404,
    )
