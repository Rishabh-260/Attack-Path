CREATE TABLE IF NOT EXISTS sessions (
    id uuid PRIMARY KEY,
    token_digest text UNIQUE NOT NULL,
    scenario_id text NOT NULL,
    state jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE IF NOT EXISTS audit_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id uuid NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    action text,
    target text,
    outcome text NOT NULL,
    message text NOT NULL,
    profile text,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX IF NOT EXISTS audit_events_session_id_idx ON audit_events (session_id, id DESC);
