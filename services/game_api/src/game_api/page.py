"""The page players open on their phones.

It is built from TypeScript in `frontend/player`. Everything it needs
comes from here, so phones only ever talk to the game API.
"""

from http import HTTPStatus
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response
from starlette.types import Scope

from game_api.dependencies import AppSettings
from game_api.problems import ProblemError

# The phone keeps its token where any script on the page could read it,
# so only our own scripts may run, and they may only talk to us.
_POLICY = "; ".join(
    (
        "default-src 'none'",
        "script-src 'self'",
        "style-src 'self'",
        "font-src 'self'",
        "img-src 'self' data:",
        "connect-src 'self'",
        "form-action 'self'",
        "base-uri 'none'",
        "frame-ancestors 'none'",
    )
)
_PAGE_HEADERS = {
    "Content-Security-Policy": _POLICY,
    # The address holds the game's code, so don't tell other sites.
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    # Check for a new page each time. It names the assets to use.
    "Cache-Control": "no-cache",
}

router = APIRouter(tags=["page"], include_in_schema=False)


@router.get("/join")
@router.get("/join/{code}")
async def player_page(settings: AppSettings) -> FileResponse:
    """Send the player page, which reads the code from its address.

    Args:
        settings (Settings): Says where the page is.

    Returns:
        FileResponse: The page. It is the same for every code.

    Raises:
        ProblemError: If the page hasn't been built, which can only
            happen outside Docker.
    """
    page = settings.player_page / "index.html"
    if not page.is_file():
        raise ProblemError(
            HTTPStatus.SERVICE_UNAVAILABLE,
            "page_not_built",
            "Run npm ci, then npm run build, in frontend/player.",
        )
    return FileResponse(page, headers=_PAGE_HEADERS)


class Assets(StaticFiles):
    """The page's scripts, styles and fonts.

    Each file's name changes with its contents, so phones may keep one
    for ever, and never ask for it again.
    """

    def __init__(self, page: Path) -> None:
        """Choose the folder, which needn't have been built yet.

        Args:
            page (Path): The folder with the built page.
        """
        super().__init__(directory=page / "assets", check_dir=False)

    async def get_response(self, path: str, scope: Scope) -> Response:
        """Send a file, if there is one.

        Args:
            path (str): The file asked for.
            scope (Scope): The request.

        Returns:
            Response: The file, or a 404 for anything else.
        """
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response
