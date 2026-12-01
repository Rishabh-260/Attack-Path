import hashlib
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable
from uuid import UUID, uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .lab import SCENARIOS, Action, Finding, HostId, Outcome, Role, State, apply_action

SCHEMA = Path(__file__).with_name("schema.sql")


class SessionNotFound(Exception):
    """No run has the supplied session token."""


@dataclass(frozen=True)
class Session:
    id: UUID
    scenario_id: str
    state: State
    created_at: datetime


@dataclass(frozen=True)
class Event:
    id: int
    created_at: datetime
    action: Action | None
    target: HostId | None
    outcome: Outcome
    message: str
    profile: str | None


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def session_from_row(row: dict | None) -> Session:
    if row is None:
        raise SessionNotFound
    state = row["state"]
    return Session(
        id=row["id"],
        scenario_id=row["scenario_id"],
        created_at=row["created_at"],
        state=State(
            role=Role(state["role"]),
            controls=state["controls"],
            visible=tuple(HostId(host) for host in state["visible"]),
            context=HostId(state["context"]),
            stage=state["stage"],
            identity=state["identity"],
        ),
    )


class Database:
    def __init__(self, host: str, name: str, user: str, password: str, port: int = 5432) -> None:
        self.parameters = {
            "host": host,
            "dbname": name,
            "user": user,
            "password": password,
            "port": port,
            "connect_timeout": 3,
        }

    def connect(self):
        return psycopg.connect(**self.parameters, row_factory=dict_row)

    def initialize(self) -> None:
        with self.connect() as conn:
            conn.execute(SCHEMA.read_text(encoding="utf-8"))

    def ready(self) -> None:
        with self.connect() as conn:
            conn.execute("SELECT 1 FROM sessions LIMIT 1")

    def create(self, token: str, scenario_id: str, state: State) -> Session:
        with self.connect() as conn:
            row = conn.execute(
                """
                INSERT INTO sessions (id, token_digest, scenario_id, state)
                VALUES (%s, %s, %s, %s)
                RETURNING id, scenario_id, state, created_at
                """,
                (uuid4(), token_digest(token), scenario_id, Jsonb(asdict(state))),
            ).fetchone()
            session = session_from_row(row)
            self.log(conn, session.id, None, None, Finding(Outcome.CREATED, "Session created."))
            return session

    def get(self, token: str) -> Session:
        with self.connect() as conn:
            return self.find(conn, token)

    def events(self, token: str, limit: int) -> list[Event]:
        with self.connect() as conn:
            session = self.find(conn, token)
            rows = conn.execute(
                """
                SELECT id, created_at, action, target, outcome, message, profile
                FROM audit_events WHERE session_id = %s ORDER BY id DESC LIMIT %s
                """,
                (session.id, limit),
            ).fetchall()
            return [Event(**row) for row in rows]

    def execute(
        self,
        token: str,
        action: Action,
        target: HostId,
        read_profile: Callable[[HostId], str],
    ) -> tuple[Session, Event]:
        with self.connect() as conn:
            session = self.find(conn, token, lock=True)
            state, finding = apply_action(
                SCENARIOS[session.scenario_id],
                session.state,
                action,
                target,
                read_profile,
            )
            if state != session.state:
                conn.execute(
                    "UPDATE sessions SET state = %s WHERE id = %s",
                    (Jsonb(asdict(state)), session.id),
                )
                session = Session(session.id, session.scenario_id, state, session.created_at)
            event = self.log(conn, session.id, action, target, finding)
            return session, event

    @staticmethod
    def find(conn, token: str, *, lock: bool = False) -> Session:
        query = "SELECT id, scenario_id, state, created_at FROM sessions WHERE token_digest = %s"
        if lock:
            query += " FOR UPDATE"
        return session_from_row(conn.execute(query, (token_digest(token),)).fetchone())

    @staticmethod
    def log(
        conn, session_id: UUID, action: Action | None, target: HostId | None, finding: Finding
    ) -> Event:
        row = conn.execute(
            """
            INSERT INTO audit_events (session_id, action, target, outcome, message, profile)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id, created_at, action, target, outcome, message, profile
            """,
            (session_id, action, target, finding.outcome, finding.message, finding.profile),
        ).fetchone()
        return Event(**row)
