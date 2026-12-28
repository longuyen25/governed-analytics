"""HTTP layer. Checks who is asking, checks the shape of the request, and calls the query layer."""
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.assistant import Assistant
from app.catalog import Catalog
from app.formatting import show
from app.identity import Directory, User, make_token, read_token
from app.planners.base import PlannerError
from app.planners.offline import OfflinePlanner
from app.query import MetricQuery, QueryError, QueryLayer, open_warehouse

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "app" / "static"
COOKIE = "session"


def make_planner():
    choice = os.environ.get("PLANNER", "offline")
    if choice == "claude":
        from app.planners.claude import ClaudePlanner
        return ClaudePlanner()
    if choice != "offline":
        raise RuntimeError("PLANNER must be 'offline' or 'claude'")
    return OfflinePlanner()


@asynccontextmanager
async def lifespan(app: FastAPI):
    connection = open_warehouse(Path(os.environ.get("WAREHOUSE_PATH", ROOT / "data" / "warehouse.duckdb")))
    app.state.layer = QueryLayer(connection, Catalog())
    app.state.directory = Directory(connection)
    app.state.assistant = Assistant(app.state.layer, make_planner())
    yield
    connection.close()


app = FastAPI(title="Governed analytics", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware,
                   allowed_hosts=os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(","))


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api") else "no-cache"
    return response


class Strict(BaseModel):
    """Unknown fields are an error, so nobody can slip in a 'role' and hope it is used."""
    model_config = ConfigDict(extra="forbid")


class SignIn(Strict):
    user_id: str = Field(max_length=10)


class QueryBody(Strict):
    metric: str = Field(max_length=60)
    start: str = Field(max_length=7)
    end: str = Field(max_length=7)
    dimensions: list[str] = Field(default=[], max_length=3)
    filters: dict[str, list[str]] = Field(default={}, max_length=5)
    sort: str = "default"
    limit: int = 500


class AskBody(Strict):
    question: str = Field(min_length=1, max_length=500)


def current_user(request: Request) -> User:
    user = read_token(request.cookies.get(COOKIE), request.app.state.directory)
    if user is None:
        raise HTTPException(401, "Sign in first.")
    return user


def describe(user: User) -> dict:
    return {"user_id": user.user_id, "name": user.name, "role": user.role, "scope": user.scope_label}


@app.exception_handler(QueryError)
async def query_error(_, error: QueryError):
    return JSONResponse({"detail": str(error)}, 400)


@app.exception_handler(PlannerError)
async def planner_error(_, error: PlannerError):
    return JSONResponse({"detail": str(error)}, 503)


# --- sign in ---------------------------------------------------------------
# A stand-in for company single sign-on: pick a demo person, no password. It is the only
# place an identity is chosen. Everything after it trusts the signed cookie alone.

def demo_sign_in_allowed():
    if os.environ.get("DEMO_SIGN_IN", "on") != "on":
        raise HTTPException(404, "Demo sign-in is turned off.")


@app.get("/api/demo-users", dependencies=[Depends(demo_sign_in_allowed)])
def demo_users(request: Request):
    return [describe(u) for u in request.app.state.directory.users.values()]


@app.post("/api/session", dependencies=[Depends(demo_sign_in_allowed)])
def sign_in(body: SignIn, request: Request, response: Response):
    user = request.app.state.directory.get(body.user_id)
    if user is None:
        raise HTTPException(404, "No such person.")
    response.set_cookie(COOKIE, make_token(user), httponly=True, samesite="strict", secure=request.url.scheme == "https")
    return describe(user)


@app.delete("/api/session")
def sign_out(response: Response):
    response.delete_cookie(COOKIE)
    return {}


# --- data ------------------------------------------------------------------

@app.get("/api/me")
def me(request: Request, user: User = Depends(current_user)):
    return {**describe(user), "planner": request.app.state.assistant.planner.name}


@app.get("/api/catalog")
def catalog(request: Request, user: User = Depends(current_user)):
    return request.app.state.layer.catalog.public()


@app.post("/api/query")
def query(body: QueryBody, request: Request, user: User = Depends(current_user)):
    result = request.app.state.layer.run(user, MetricQuery(
        body.metric, body.start, body.end, tuple(body.dimensions),
        {k: tuple(v) for k, v in body.filters.items()}, body.sort, body.limit))
    rows = [{**dict(zip(result.columns, r)), "value": None if r[-1] is None else float(r[-1]), "text": show(r[-1], result.unit)}
            for r in result.rows]
    return {"metric": body.metric, "label": result.label, "unit": result.unit, "scope": user.scope_label, "rows": rows, "sql": result.sql}


@app.post("/api/ask")
def ask(body: AskBody, request: Request, user: User = Depends(current_user)):
    reply = request.app.state.assistant.ask(user, body.question)
    return {
        "status": reply.status, "text": reply.text, "scope": reply.scope, "definition": reply.definition,
        "tables": reply.tables, "not_verified": reply.not_verified, "blocked": reply.blocked,
        "sql": [r.sql for r in reply.results],
    }


@app.get("/api/health")
def health():
    return {"ok": True}


# --- pages -----------------------------------------------------------------

@app.get("/")
@app.get("/attainment")
@app.get("/renewals")
def page():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
