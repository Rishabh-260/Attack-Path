"""Check the running range through HTTP, using only the Python standard library."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def run(origin, key):
    def call(path, token=None, body=None, status=200):
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        request = Request(origin + path, data, headers)
        try:
            response = urlopen(request, timeout=10)
        except HTTPError as exc:
            response = exc
        with response:
            assert response.status == status, (path, response.status, status)
            return json.load(response)

    def new_session(scenario, *, role="participant", controls=None):
        return call(
            "/api/session",
            key,
            {"scenario": scenario, "role": role, "controls": controls or {}},
            status=201,
        )["token"]

    def perform(token, action, target):
        return call("/api/actions", token, {"action": action, "target": target})

    assert call("/healthz") == {"status": "ok"}
    assert {scenario["id"] for scenario in call("/api/scenarios")} == {
        "misplaced-report",
        "shared-directory",
    }
    assert "/api/actions" in call("/openapi.json")["paths"]
    call("/api/session", status=401)
    call("/api/session", "invalid", {"scenario": "misplaced-report"}, status=403)
    call(
        "/api/session",
        key,
        {"scenario": "misplaced-report", "controls": {"unknown": True}},
        status=422,
    )

    participant = new_session("misplaced-report")
    observer = new_session("misplaced-report", role="observer")
    assert [action["id"] for action in call("/api/session", observer)["actions"]] == [
        "discover",
        "inspect",
    ]
    assert perform(observer, "check_access", "portal")["event"]["outcome"] == "denied"
    assert perform(observer, "discover", "portal")["session"]["completed_stages"] == 0
    assert perform(participant, "inspect", "vault")["event"]["outcome"] == "denied"
    call("/api/actions", participant, {"action": "inspect", "target": "127.0.0.1"}, status=422)

    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(lambda _: perform(participant, "discover", "portal"), range(4)))
    assert sorted(response["event"]["outcome"] for response in responses) == [
        "advanced",
        "observed",
        "observed",
        "observed",
    ]
    assert perform(participant, "check_access", "portal")["event"]["outcome"] == "out_of_order"
    assert perform(participant, "inspect", "reports")["event"]["profile"]
    assert (
        perform(participant, "review_exposure", "reports")["session"]["identity"]
        == "demo-reporting"
    )
    assert perform(participant, "check_access", "directory")["event"]["outcome"] == "advanced"
    assert perform(participant, "change_context", "vault")["session"]["context"] == "vault"
    assert call("/api/session", participant)["completed_stages"] == 5
    participant_events = call("/api/audit", participant)
    observer_events = call("/api/audit", observer)
    assert len(participant_events) == 11
    assert len(observer_events) == 3
    assert {event["id"] for event in participant_events}.isdisjoint(
        event["id"] for event in observer_events
    )
    assert call("/api/audit?limit=1", participant) == participant_events[:1]
    assert participant not in json.dumps(participant_events)

    protected = new_session("shared-directory", controls={"permissive_zone_policy": False})
    for action, target in (
        ("discover", "directory"),
        ("inspect", "portal"),
        ("review_exposure", "directory"),
        ("check_access", "portal"),
    ):
        assert perform(protected, action, target)["event"]["outcome"] == "advanced"
    blocked = perform(protected, "change_context", "vault")
    assert blocked["event"]["outcome"] == "blocked"
    assert blocked["session"]["context"] == "directory"
    assert blocked["session"]["completed_stages"] == 4
    assert call("/api/audit?limit=1", protected)[0]["outcome"] == "blocked"
    print(
        "HTTP smoke checks passed for both scenarios, roles, audit isolation, and concurrent requests."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", help="Range URL. Defaults to the local Compose port in .env.")
    args = parser.parse_args()
    env_file = Path(__file__).resolve().parents[1] / ".env"
    settings = dict(line.split("=", 1) for line in env_file.read_text().splitlines() if "=" in line)
    run(
        (args.origin or f"http://127.0.0.1:{settings.get('RANGE_PORT', '8080')}").rstrip("/"),
        settings["RANGE_OPERATOR_KEY"],
    )
