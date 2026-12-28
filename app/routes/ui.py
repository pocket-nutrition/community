"""HTMX/Jinja2 UI routes — public read-only portal."""
from __future__ import annotations

import asyncio
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app import contributor
from app import db as pg_db
from app import feedback_catalog
from app import redis_store
from app.completeness import EFSA_FCDB_SOURCES
from app.completeness import SOURCES as _SOURCES_WITH_METHOD_GROUPING
from app.completeness import Completeness, MappingTally, build_completeness, is_verified_mapping
from app.config import settings
from app.contributor import ApiAnswer, Session
from app.i18n import LANG_COOKIE, SUPPORTED, format_number, format_percent, i18n_context, resolve_lang
from app.routes.ingredients import _resolve_serving_units
from app.schemas import CookingRelationship, Ingredient
from app.search import search_ingredients
from app.static_assets import static_url

router = APIRouter(prefix="/ui", tags=["ui"])
templates = Jinja2Templates(directory="app/templates", context_processors=[i18n_context, contributor.session_context])

# The Knowledge Editor install guide lives in the public docs; /ui/knowledge-editor stays as a
# redirect for older links.
KNOWLEDGE_EDITOR_GUIDE_URL = "https://pocketnutrition.org/docs/contribute/knowledge-editor"
# "Contribute" in the site bar opens the guide that starts with the easy path (report a wrong value);
# the Knowledge Editor guide stays in the shared footer, under Docs.
CONTRIBUTE_GUIDE_URL = "https://pocketnutrition.org/docs/contribute/food-dataset"
# Each data source's name as its publisher writes it, the same in every language.
SOURCE_LABELS = {
    "ciqual": "Ciqual",
    "mccance": "McCance",
    "usda": "USDA FNDDS",
    "usda_foundation": "USDA Foundation",
    "usda_sr": "USDA SR Legacy",
    "bls": "BLS",
    "nevo": "NEVO",
    "matvaretabellen": "Matvaretabellen",
    "livsmedelsverket": "Livsmedelsverket",
    "frida": "Frida",
    "fineli": "Fineli",
    "isgem": "ÍSGEM",
    "crea": "CREA",
    "off": "Open Food Facts",
}
templates.env.globals["knowledge_editor_guide_url"] = KNOWLEDGE_EDITOR_GUIDE_URL
templates.env.globals["contribute_guide_url"] = CONTRIBUTE_GUIDE_URL
templates.env.globals["source_labels"] = SOURCE_LABELS
templates.env.globals["static_url"] = static_url
templates.env.filters["num"] = format_number
templates.env.filters["pct"] = format_percent

_ONE_YEAR = 365 * 24 * 3600


@router.get("/lang/{lang_code}", include_in_schema=False)
def set_lang(lang_code: str, next: str = "/ui/ingredients") -> RedirectResponse:
    if lang_code not in SUPPORTED:
        raise HTTPException(status_code=404, detail="Unsupported language")
    # Only allow same-site relative redirects.
    target = next if next.startswith("/") and not next.startswith("//") else "/ui/ingredients"
    response = RedirectResponse(target, status_code=303)
    response.set_cookie(LANG_COOKIE, lang_code, max_age=_ONE_YEAR, samesite="lax")
    return response

PAGE_SIZE = 50


@router.get("/stats", response_class=HTMLResponse)
def stats_page(request: Request) -> HTMLResponse:
    stats = redis_store.get_dashboard_stats()
    training_pairs = pg_db.get_training_pairs_stats()
    return templates.TemplateResponse(request, "stats.html", {
        "request": request,
        "stats": stats,
        "training_pairs": training_pairs,
    })


@router.get("/dashboard", include_in_schema=False)
def dashboard_redirect() -> RedirectResponse:
    return RedirectResponse("/ui/stats", status_code=301)


@router.get("/about", response_class=HTMLResponse)
def about_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "about.html", {"request": request})


@router.get("/knowledge-editor", include_in_schema=False)
def knowledge_editor_page() -> RedirectResponse:
    return RedirectResponse(KNOWLEDGE_EDITOR_GUIDE_URL, status_code=301)


def render_not_found(request: Request, slug: str | None = None) -> HTMLResponse:
    """The styled 404 page: an unknown ingredient names its ID and offers a search for it."""
    return templates.TemplateResponse(
        request, "error.html",
        {"request": request, "status": 404, "missing_slug": slug,
         "search_query": slug.replace("_", " ") if slug else ""},
        status_code=404,
    )


_SORT_KEYS = ("name", "confidence_asc", "confidence_desc")
DEFAULT_SORT = "confidence_desc"


@router.get("/ingredients", response_class=HTMLResponse)
def ingredients_page(
    request: Request, q: str = "", group: str = "", page: int = 1, sort: str = DEFAULT_SORT,
) -> HTMLResponse:
    sort = sort if sort in _SORT_KEYS else DEFAULT_SORT
    page = max(1, page)
    slugs = _get_slugs(group or None)
    ingredients, completeness, pagination = _paginate(slugs, page, q=q or None, sort=sort)
    group_counts = redis_store.count_ingredients_by_group()
    return templates.TemplateResponse(request, "ingredients.html", {
        "request": request,
        "ingredients": ingredients,
        "completeness": completeness,
        "q": q,
        "group": group,
        "sort": sort,
        "group_counts": group_counts,
        "total_all": sum(group_counts.values()),
        **pagination,
    })


@router.get("/ingredients/search", response_class=HTMLResponse)
def ingredients_search(
    request: Request, q: str = "", group: str = "", page: int = 1, sort: str = DEFAULT_SORT,
) -> HTMLResponse:
    sort = sort if sort in _SORT_KEYS else DEFAULT_SORT
    page = max(1, page)
    slugs = _get_slugs(group or None)
    ingredients, completeness, pagination = _paginate(slugs, page, q=q or None, sort=sort)
    response = templates.TemplateResponse(request, "partials/ingredient_rows.html", {
        "request": request,
        "ingredients": ingredients,
        "completeness": completeness,
        "q": q,
        "group": group,
        "sort": sort,
        **pagination,
    })
    # Keep the browser URL on the full page (not this partial) so searches
    # are shareable and survive a reload.
    params = urlencode({
        k: v for k, v in (("q", q), ("group", group), ("sort", sort if sort != DEFAULT_SORT else ""), ("page", page if page > 1 else ""))
        if v
    })
    response.headers["HX-Push-Url"] = f"/ui/ingredients?{params}" if params else "/ui/ingredients"
    return response


@router.get("/ingredients/{slug}/predictions", response_class=HTMLResponse)
async def ingredient_predictions(request: Request, slug: str) -> HTMLResponse:
    data = redis_store.get_ingredient(slug)
    if data is None:
        # An htmx fragment: the page around it already says what is missing.
        return HTMLResponse("", status_code=404)
    ingredient = Ingredient(**data)
    relationships = [
        CookingRelationship(**redis_store.get_relationship(r_id, method))
        for r_id, method in redis_store.list_relationship_keys()
        if r_id == slug
    ]
    methods: list[str] = [rel.cooking_method for rel in relationships]
    if ingredient.can_eat_raw is True and "raw" not in methods:
        methods = ["raw"] + methods

    async def fetch_method(client: httpx.AsyncClient, method: str) -> tuple[str, dict | str]:
        payload = [{
            "name": ingredient.name("en"),
            "ingredientId": ingredient.id,
            "quantity": 100.0,
            "unit": "g",
            "cookingMethod": method,
            "measuredState": "raw",
        }]
        try:
            resp = await client.post(
                f"{settings.api_url}/nutrition",
                json=payload,
                timeout=5.0,
            )
            resp.raise_for_status()
            items = resp.json()
            return method, items[0] if items else {}
        except Exception as exc:
            return method, str(exc)

    results: dict[str, dict | str] = {}
    if methods:
        async with httpx.AsyncClient() as client:
            pairs = await asyncio.gather(*(fetch_method(client, m) for m in methods))
        results = dict(pairs)

    return templates.TemplateResponse(
        request,
        "partials/nutrition_predictions.html",
        {"request": request, "ingredient": ingredient, "results": results, "methods": methods},
    )


def _methods_for_source(source: str, slug: str) -> dict[str, str]:
    """Return {source_id: cooking_method} for all mappings of source → slug."""
    buckets = redis_store.list_source_ids_for_ingredient_by_method(source, slug)
    return {sid: method for method, ids in buckets.items() for sid in ids}


@router.get("/ingredients/{slug}", response_class=HTMLResponse)
async def ingredient_detail(request: Request, slug: str) -> HTMLResponse:
    data = redis_store.get_ingredient(slug)
    if data is None:
        return render_not_found(request, slug)
    ingredient = Ingredient(**data)
    serving_units = _resolve_serving_units(data, redis_store.get_unit_types())
    relationships = [
        CookingRelationship(**redis_store.get_relationship(r_id, method))
        for r_id, method in redis_store.list_relationship_keys()
        if r_id == slug
    ]
    source_mappings = {
        source: redis_store.list_mappings_for_ingredient(source, slug)
        for source in _SOURCES_WITH_METHOD_GROUPING
    }
    ciqual_ids = [m["source_id"] for m in source_mappings["ciqual"]]
    mccance_ids = [m["source_id"] for m in source_mappings["mccance"]]
    usda_ids = [m["source_id"] for m in source_mappings["usda"]]
    usda_foundation_ids = [m["source_id"] for m in source_mappings["usda_foundation"]]
    usda_sr_ids = [m["source_id"] for m in source_mappings["usda_sr"]]
    bls_ids = [m["source_id"] for m in source_mappings["bls"]]
    efsa_fcdb_ids = {
        source: [m["source_id"] for m in source_mappings[source]] for source in EFSA_FCDB_SOURCES
    }
    ref_methods = {
        source: _methods_for_source(source, slug)
        for source in _SOURCES_WITH_METHOD_GROUPING
    }
    all_mappings = [m for maps in source_mappings.values() for m in maps]
    mapping_keys = [_mapping_vote_key(m) for m in all_mappings]
    votes_by_key = await _get_mapping_votes(mapping_keys)
    for m, key in zip(all_mappings, mapping_keys):
        m["votes"] = votes_by_key.get(key, {"upvotes": 0, "downvotes": 0})
    mapping_votes = {key: m["votes"] for m, key in zip(all_mappings, mapping_keys)}
    relationship_keys = [_relationship_vote_key(rel) for rel in relationships]
    relationship_votes_by_key = await _get_relationship_votes(relationship_keys)
    relationship_votes = {
        key: relationship_votes_by_key.get(key, {"upvotes": 0, "downvotes": 0})
        for key in relationship_keys
    }
    tally = MappingTally(
        total=len(all_mappings),
        verified=sum(1 for m in all_mappings if is_verified_mapping(m)),
    )
    completeness = build_completeness(data, tally, len(relationships))
    return templates.TemplateResponse(
        request,
        "ingredient_detail.html",
        {
            "request": request,
            "ingredient": ingredient,
            "completeness": completeness,
            "serving_units": serving_units,
            "relationships": relationships,
            "source_mappings": source_mappings,
            "ciqual_rows": pg_db.get_ciqual_rows(ciqual_ids),
            "mccance_rows": pg_db.get_mccance_rows(mccance_ids),
            "usda_rows": pg_db.get_usda_rows(usda_ids),
            "usda_foundation_rows": pg_db.get_usda_foundation_rows(usda_foundation_ids),
            "usda_sr_rows": pg_db.get_usda_sr_rows(usda_sr_ids),
            "bls_rows": pg_db.get_bls_rows(bls_ids),
            "efsa_fcdb_rows": pg_db.get_efsa_fcdb_rows(efsa_fcdb_ids),
            "usda_cooking_yield_rows": pg_db.get_usda_cooking_yield_rows(ingredient.name("en")),
            "ref_methods": ref_methods,
            "mapping_votes": mapping_votes,
            "relationship_votes": relationship_votes,
            "training_pairs": pg_db.get_ingredient_training_pairs(slug),
            "feedback_categories": feedback_catalog.categories_for(resolve_lang(request)),
        },
    )


async def _post_feedback(payload: dict, session: Session) -> ApiAnswer:
    """Forward a feedback report to pocket-nutrition-api, which owns the feedback_report
    table. Community never writes it directly — see FeedbackReport.kt's doc comment."""
    return await contributor.call_api("POST", "/feedback", session, json=payload)


def _feedback_result(
    request: Request, message: str, status: int, ok: bool = False, offer_signin: bool = False,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "partials/feedback_result.html",
        {"request": request, "ok": ok, "message": message, "offer_signin": offer_signin}, status_code=status,
    )


@router.post("/ingredients/{slug}/feedback", response_class=HTMLResponse,
             dependencies=[Depends(contributor.require_same_site)])
async def submit_feedback(
    request: Request,
    slug: str,
    category: str = Form(...),
    code: str = Form(...),
    value: str = Form(""),
    unit: str = Form(""),
    comment: str = Form(""),
) -> HTMLResponse:
    t = i18n_context(request)["t"]
    lang = i18n_context(request)["lang"]

    valid_codes = feedback_catalog.CODES_BY_CATEGORY.get(category)
    if valid_codes is None or code not in valid_codes:
        return _feedback_result(request, t["feedback_error_invalid"], 400)

    data = redis_store.get_ingredient(slug)
    if data is None:
        raise HTTPException(status_code=404, detail="Ingredient not found")
    ingredient = Ingredient(**data)
    reported_name = ingredient.name(lang)

    value = value.strip()
    comment = comment.strip()
    is_free_comment = category == "other" and code == "free"
    if is_free_comment:
        if not comment:
            return _feedback_result(request, t["feedback_error_empty"], 400)
        corrections = []
    else:
        if not value:
            return _feedback_result(request, t["feedback_error_empty"], 400)
        corrections = [{"category": category, "code": code, "value": value, "unit": unit.strip() or None}]

    payload = {
        "name": reported_name,
        "ingredientId": ingredient.id,
        "corrections": corrections,
        "comment": comment or None,
        "sourceSurface": "community",
    }
    session = contributor.current_session(request)
    answer = await _post_feedback(payload, session) if session else ApiAnswer(error="account_required")
    if answer.is_ok:
        return _feedback_result(request, t["feedback_success"], 200, ok=True)
    response = _feedback_result(
        request, contributor.refusal_message(answer, t, "feedback_error_server"),
        contributor.REFUSED_STATUS.get(answer.error or "", 502), offer_signin=contributor.is_signed_out(answer),
    )
    if contributor.is_signed_out(answer):
        contributor.close_session(response)
    return response


_VALID_VOTE_DIRECTIONS = {"up", "down"}


def _vote_result(
    request: Request, template: str, answer: ApiAnswer, votes: dict | None, direction: str, context: dict,
) -> HTMLResponse:
    """The vote buttons again: with the new totals, or the current ones and why the vote was refused."""
    t = i18n_context(request)["t"]
    response = templates.TemplateResponse(
        request, template,
        {
            "request": request,
            **context,
            "votes": votes or {"upvotes": 0, "downvotes": 0},
            "chosen": direction if answer.is_ok else None,
            "error": None if answer.is_ok else contributor.refusal_message(answer, t, "mapping_vote_error"),
            "offer_signin": contributor.is_signed_out(answer),
        },
        status_code=200 if answer.is_ok else contributor.REFUSED_STATUS.get(answer.error or "", 502),
    )
    if contributor.is_signed_out(answer):
        contributor.close_session(response)
    return response


def _mapping_vote_key(mapping: dict) -> str:
    return f"{mapping['source']}:{mapping['source_id']}:{mapping.get('cooking_method') or 'raw'}"


async def _get_mapping_votes(keys: list[str]) -> dict[str, dict]:
    """Batch-fetch current confidence tallies for the mapping associations shown on this
    page, from pocket-nutrition-api's mapping_vote_tally table. Falls back to all-zero
    tallies if the api is unreachable — a vote-count hiccup must never break the page."""
    if not keys:
        return {}
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{settings.api_url}/mappings/votes",
                params=[("key", k) for k in keys],
                timeout=5.0,
            )
        resp.raise_for_status()
        return resp.json()
    except httpx.HTTPError:
        return {}


async def _post_mapping_vote(payload: dict, session: Session) -> ApiAnswer:
    """Forward a confidence vote to pocket-nutrition-api, which owns the mapping_vote_tally
    table. Community never writes it directly — same side-channel pattern as _post_feedback."""
    return await contributor.call_api("POST", "/mappings/vote", session, json=payload)


@router.post("/ingredients/{slug}/mappings/vote", response_class=HTMLResponse,
             dependencies=[Depends(contributor.require_same_site)])
async def vote_mapping(
    request: Request,
    slug: str,
    source: str = Form(...),
    source_id: str = Form(...),
    cooking_method: str = Form(...),
    direction: str = Form(...),
    dom_suffix: str = Form(""),
) -> HTMLResponse:
    if source not in _SOURCES_WITH_METHOD_GROUPING or direction not in _VALID_VOTE_DIRECTIONS:
        return HTMLResponse("Invalid vote", status_code=400)

    data = redis_store.get_ingredient(slug)
    if data is None:
        raise HTTPException(status_code=404, detail="Ingredient not found")

    payload = {
        "source": source,
        "sourceId": source_id,
        "cookingMethod": cooking_method,
        "direction": direction,
        "sourceSurface": "community",
    }
    session = contributor.current_session(request)
    answer = await _post_mapping_vote(payload, session) if session else ApiAnswer(error="account_required")
    votes = answer.body if answer.is_ok else (await _get_mapping_votes([f"{source}:{source_id}:{cooking_method}"])).get(f"{source}:{source_id}:{cooking_method}")
    return _vote_result(
        request, "partials/mapping_vote.html", answer, votes, direction,
        {"ingredient_id": slug, "source": source, "source_id": source_id, "cooking_method": cooking_method, "dom_suffix": dom_suffix},
    )


def _relationship_vote_key(rel: CookingRelationship) -> str:
    return f"{rel.raw_id}:{rel.cooking_method}"


async def _get_relationship_votes(keys: list[str]) -> dict[str, dict]:
    """Batch-fetch current confidence tallies for the cooking relationships shown on this
    page, from pocket-nutrition-api's relationship_vote_tally table. Falls back to all-zero
    tallies if the api is unreachable — a vote-count hiccup must never break the page."""
    if not keys:
        return {}
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{settings.api_url}/relationships/votes",
                params=[("key", k) for k in keys],
                timeout=5.0,
            )
        resp.raise_for_status()
        return resp.json()
    except httpx.HTTPError:
        return {}


async def _post_relationship_vote(payload: dict, session: Session) -> ApiAnswer:
    """Forward a confidence vote to pocket-nutrition-api, which owns the relationship_vote_tally
    table. Community never writes it directly — same side-channel pattern as _post_feedback."""
    return await contributor.call_api("POST", "/relationships/vote", session, json=payload)


@router.post("/ingredients/{slug}/relationships/vote", response_class=HTMLResponse,
             dependencies=[Depends(contributor.require_same_site)])
async def vote_relationship(
    request: Request,
    slug: str,
    cooking_method: str = Form(...),
    direction: str = Form(...),
    dom_suffix: str = Form(""),
) -> HTMLResponse:
    if direction not in _VALID_VOTE_DIRECTIONS:
        return HTMLResponse("Invalid vote", status_code=400)

    data = redis_store.get_ingredient(slug)
    if data is None:
        raise HTTPException(status_code=404, detail="Ingredient not found")

    payload = {
        "ingredientId": slug,
        "cookingMethod": cooking_method,
        "direction": direction,
        "sourceSurface": "community",
    }
    session = contributor.current_session(request)
    answer = await _post_relationship_vote(payload, session) if session else ApiAnswer(error="account_required")
    votes = answer.body if answer.is_ok else (await _get_relationship_votes([f"{slug}:{cooking_method}"])).get(f"{slug}:{cooking_method}")
    return _vote_result(
        request, "partials/relationship_vote.html", answer, votes, direction,
        {"ingredient_id": slug, "cooking_method": cooking_method, "dom_suffix": dom_suffix},
    )


def _get_slugs(food_group: str | None) -> list[str]:
    if food_group:
        return redis_store.list_slugs_by_group(food_group)
    return sorted(redis_store.list_ingredient_keys())


def _paginate(
    slugs: list[str],
    page: int,
    q: str | None,
    sort: str = "name",
) -> tuple[list[Ingredient], dict[str, Completeness], dict]:
    tallies = redis_store.build_mapping_tallies()
    rel_counts = redis_store.build_relationship_counts()

    def score(data: dict) -> Completeness:
        tally = tallies.get(data["id"], MappingTally())
        return build_completeness(data, tally, rel_counts.get(data["id"], 0))

    if q or sort != "name":
        all_data = redis_store.mget_ingredients(slugs)
        if q:
            all_data = search_ingredients(all_data, q)
        if sort != "name":
            all_data.sort(key=lambda d: score(d).overall, reverse=(sort == "confidence_desc"))
        total = len(all_data)
        offset = (page - 1) * PAGE_SIZE
        page_data = all_data[offset:offset + PAGE_SIZE]
    else:
        total = len(slugs)
        offset = (page - 1) * PAGE_SIZE
        page_data = redis_store.mget_ingredients(slugs[offset:offset + PAGE_SIZE])

    ingredients = [Ingredient(**d) for d in page_data]
    completeness = {d["id"]: score(d) for d in page_data}

    total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    return ingredients, completeness, {
        "page": page,
        "total": total,
        "total_pages": total_pages,
        "page_start": offset + 1 if total > 0 else 0,
        "page_end": min(offset + PAGE_SIZE, total),
    }
