import os
import secrets
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from psycopg import OperationalError
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .db import Database, Session, SessionNotFound
from .fixture import read_profile
from .lab import (
    ACTION_LABELS,
    HOSTS,
    SCENARIOS,
    Action,
    HostId,
    Outcome,
    Role,
    State,
    allowed_actions,
)

STATIC = Path(__file__).with_name("static")
Bearer = Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]


class CreateSession(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: str = Field(max_length=40)
    role: Role = Role.PARTICIPANT
    controls: dict[str, StrictBool] = Field(default_factory=dict, max_length=10)


class ActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Action
    target: HostId


class ControlView(BaseModel):
    id: str
    label: str
    enabled_by_default: bool = True


class ScenarioView(BaseModel):
    id: str
    name: str
    description: str
    controls: list[ControlView]


class HostView(BaseModel):
    id: HostId
    name: str
    zone: str
    service: str


class ActionView(BaseModel):
    id: Action
    label: str


class StageView(BaseModel):
    label: str
    clue: str | None = None


class SessionView(BaseModel):
    id: UUID
    scenario: str
    name: str
    role: Role
    controls: dict[str, bool]
    created_at: datetime
    completed_stages: int
    stages: list[StageView]
    identity: str
    context: HostId
    hosts: list[HostView]
    actions: list[ActionView]


class SessionCreated(BaseModel):
    token: str
    session: SessionView


class EventView(BaseModel):
    id: int
    created_at: datetime
    action: Action | None
    target: HostId | None
    outcome: Outcome
    message: str
    profile: str | None


class ActionResponse(BaseModel):
    session: SessionView
    event: EventView


def session_view(session: Session) -> SessionView:
    scenario = SCENARIOS[session.scenario_id]
    state = session.state
    return SessionView(
        id=session.id,
        scenario=scenario.id,
        name=scenario.name,
        role=state.role,
        controls=state.controls,
        created_at=session.created_at,
        completed_stages=state.stage,
        stages=[
            StageView(
                label=ACTION_LABELS[step.action], clue=step.clue if index == state.stage else None
            )
            for index, step in enumerate(scenario.steps)
        ],
        identity=state.identity,
        context=state.context,
        hosts=[
            HostView(id=host.id, name=host.name, zone=host.zone, service=host.service)
            for host in (HOSTS[host_id] for host_id in state.visible)
        ],
        actions=[
            ActionView(id=action, label=ACTION_LABELS[action])
            for action in allowed_actions(state.role)
        ],
    )


def create_app(
    database: Database | None = None,
    operator_key: str | None = None,
    *,
    profile_reader=read_profile,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.operator_key = (
            operator_key if operator_key is not None else os.environ["RANGE_OPERATOR_KEY"]
        )
        if len(app.state.operator_key) < 32:
            raise ValueError("RANGE_OPERATOR_KEY must contain at least 32 characters.")
        app.state.database = (
            database
            if database is not None
            else Database(
                host=os.environ.get("POSTGRES_HOST", "db"),
                name=os.environ.get("POSTGRES_DB", "attack_path"),
                user=os.environ.get("POSTGRES_USER", "attack_path"),
                password=os.environ["POSTGRES_PASSWORD"],
                port=int(os.environ.get("POSTGRES_PORT", "5432")),
            )
        )
        await run_in_threadpool(app.state.database.initialize)
        yield

    app = FastAPI(
        title="Attack Path", version="1.0.0", lifespan=lifespan, docs_url=None, redoc_url=None
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.middleware("http")
    async def response_headers(request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(SessionNotFound)
    def invalid_session(_request, _exc):
        return JSONResponse(
            {"detail": "Invalid session token."},
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )

    @app.exception_handler(OperationalError)
    def database_unavailable(_request, _exc):
        return JSONResponse({"detail": "Storage is temporarily unavailable."}, status_code=503)

    @app.get("/", include_in_schema=False)
    def dashboard():
        return FileResponse(STATIC / "index.html")

    @app.get("/healthz")
    def health(request: Request):
        request.app.state.database.ready()
        return {"status": "ok"}

    @app.get("/api/scenarios")
    def scenarios() -> list[ScenarioView]:
        return [
            ScenarioView(
                id=scenario.id,
                name=scenario.name,
                description=scenario.description,
                controls=[
                    ControlView(id=control.id, label=control.label) for control in scenario.controls
                ],
            )
            for scenario in SCENARIOS.values()
        ]

    @app.post("/api/session", status_code=201)
    def create_session(payload: CreateSession, bearer: Bearer, request: Request) -> SessionCreated:
        if not secrets.compare_digest(
            bearer.credentials.encode(), request.app.state.operator_key.encode()
        ):
            raise HTTPException(403, "Invalid operator key.")
        scenario = SCENARIOS.get(payload.scenario)
        if scenario is None:
            raise HTTPException(404, "Unknown scenario.")
        controls = dict.fromkeys((control.id for control in scenario.controls), True)
        if payload.controls.keys() - controls.keys():
            raise HTTPException(422, "Unknown control for this scenario.")
        controls.update(payload.controls)
        state = State(payload.role, controls, (scenario.entry,), scenario.entry)
        token = secrets.token_urlsafe(32)
        session = request.app.state.database.create(token, scenario.id, state)
        return SessionCreated(token=token, session=session_view(session))

    @app.get("/api/session")
    def current_session(bearer: Bearer, request: Request) -> SessionView:
        return session_view(request.app.state.database.get(bearer.credentials))

    @app.post("/api/actions")
    def execute_action(payload: ActionRequest, bearer: Bearer, request: Request) -> ActionResponse:
        session, event = request.app.state.database.execute(
            bearer.credentials,
            payload.action,
            payload.target,
            profile_reader,
        )
        return ActionResponse(
            session=session_view(session),
            event=EventView.model_validate(event, from_attributes=True),
        )

    @app.get("/api/audit")
    def audit(
        bearer: Bearer, request: Request, limit: Annotated[int, Query(ge=1, le=100)] = 25
    ) -> list[EventView]:
        return [
            EventView.model_validate(event, from_attributes=True)
            for event in request.app.state.database.events(bearer.credentials, limit)
        ]

    return app


app = create_app()
