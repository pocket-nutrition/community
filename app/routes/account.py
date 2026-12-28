"""Sign-in with a Vault account, sign-out, and the reports, for moderators."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.responses import Response

from app import contributor, feedback_catalog, redis_store
from app.config import settings
from app.i18n import i18n_context
from app.routes.ui import templates
from app.schemas import Ingredient

router = APIRouter(prefix="/ui", tags=["ui"])

REPORTS_PAGE_SIZE = 50


@router.get("/signin", include_in_schema=False)
def signin(next: str = contributor.HOME) -> RedirectResponse:
    response = RedirectResponse("", status_code=303)
    state = contributor.start_signin(response, next)
    # In the fragment, which browsers send to no server.
    response.headers["Location"] = f"{settings.me_url.rstrip('/')}/#dataset-signin={state}"
    response.headers["Cache-Control"] = "no-store"
    return response


@router.post("/signin/return", include_in_schema=False)
async def signin_return(request: Request, token: str = Form(""), state: str = Form("")) -> Response:
    """The vault viewer posts here. Without the state this browser was given, someone else's token could be
    slipped in and the visitor would report under that account."""
    next_path = contributor.finish_signin(request, state)
    if next_path is None:
        return _signin_failed(request, "signin_failed_expired", 400)
    answer = await contributor.ask_vault(token)
    if not answer.is_ok or not isinstance(answer.body, dict):
        return _signin_failed(request, "signin_failed_vault", 502)
    response = RedirectResponse(next_path, status_code=303)
    contributor.open_session(response, token, is_moderator=answer.body.get("role") == "moderator")
    contributor.forget_signin(response)
    return response


def _signin_failed(request: Request, message_key: str, status: int) -> HTMLResponse:
    t = i18n_context(request)["t"]
    response = templates.TemplateResponse(
        request, "message.html",
        {"title": t["signin_failed_title"], "text": t[message_key], "signin_path": "/ui/signin"}, status_code=status,
    )
    contributor.forget_signin(response)
    return response


@router.post("/signout", include_in_schema=False, dependencies=[Depends(contributor.require_same_site)])
async def signout(request: Request) -> RedirectResponse:
    session = contributor.current_session(request)
    if session is not None:
        await contributor.revoke(session.token)
    response = RedirectResponse(contributor.HOME, status_code=303)
    contributor.close_session(response)
    return response


@router.get("/reports", response_class=HTMLResponse)
async def reports_page(request: Request, page: int = 1) -> HTMLResponse:
    page = max(1, page)
    t, lang = i18n_context(request)["t"], i18n_context(request)["lang"]
    session = contributor.current_session(request)
    if session is None:
        answer = contributor.ApiAnswer(error="account_required")
    else:
        answer = await contributor.call_api(
            "GET", "/feedback", session, params={"offset": (page - 1) * REPORTS_PAGE_SIZE, "limit": REPORTS_PAGE_SIZE},
        )
    if not answer.is_ok:
        response = templates.TemplateResponse(
            request, "message.html",
            {"title": t["reports_title"], "text": contributor.refusal_message(answer, t, "reports_unavailable"),
             "offer_signin": contributor.is_signed_out(answer)},
            status_code=contributor.REFUSED_STATUS.get(answer.error or "", 502),
        )
        if contributor.is_signed_out(answer):
            contributor.close_session(response)
    else:
        total = answer.body["total"]
        response = templates.TemplateResponse(request, "reports.html", {
            "reports": [_row(report, lang) for report in answer.body["reports"]],
            "total": total, "page": page,
            "total_pages": max(1, -(-total // REPORTS_PAGE_SIZE)),
        })
    response.headers["Cache-Control"] = "no-store"
    return response


def _row(report: dict, lang: str) -> dict:
    """The report with readable labels, and the food's current name when the dataset holds it."""
    data = redis_store.get_ingredient(report["ingredientId"]) if report.get("ingredientId") else None
    return {
        **report,
        "food": Ingredient(**data).name(lang) if data else report["name"],
        "has_page": data is not None,
        "corrections": [
            {**c, "label": feedback_catalog.error_label(c["category"], c["code"], lang)} for c in report["corrections"]
        ],
    }
