# Attack Path

Attack Path is a local enterprise cyber range for exploring how identity exposure, broad role grants, and weak zone policies affect access. Four Linux containers represent a staff portal, reporting service, directory, and finance vault. A FastAPI control plane serves the dashboard and scoped agent API. PostgreSQL keeps session state and audit events.

The scenarios use fictional identities, inert credential markers, and modeled misconfigurations. Discovering a service reveals a fixture from the current scenario. Inspecting a service reads its fixed profile endpoint. Role checks and cross-zone movement update simulation state.

## Run locally

Use Python 3.12 and Docker Compose with the Linux container engine running.

```sh
python scripts/init_env.py
docker compose up --build --wait
```

Open [the range dashboard](http://127.0.0.1:8080) and enter the `RANGE_OPERATOR_KEY` from `.env`. The setup script generates a random operator key and PostgreSQL password. It preserves an existing `.env`. Change `RANGE_PORT` in that file if 8080 is occupied.

1. Start **Misplaced report** as a **Participant** with the default controls. The scenario panel gives a clue for the current stage. Choose an action and a visible target, then review the finding in the audit trail.
2. Start a second run of the same scenario and clear **Permissive zone policy**. Compare the final action and audit entry with the first run.
3. Choose **Shared directory export** to trace a different demo identity. Use an **Observer** session to examine the entry host with limited permissions.

Use **Session token** in the action console to copy a session's bearer token. The browser keeps it in memory for the open session. Use the copied token to resume that run or connect an API client.

Run `docker compose down` to stop the range. The named PostgreSQL volume preserves sessions and audit history between starts.

## Network layout

| Network | Services | Purpose |
| --- | --- | --- |
| Entry | API | Publishes the dashboard and API on the host loopback address |
| Edge | API, portal | Staff portal fixture |
| Services | API, reports, directory | Reporting and identity fixtures |
| Restricted | API, vault | Finance fixture |
| Control | API, PostgreSQL | Session and audit storage |

The four networks behind the API use Compose's internal network setting. Each fixture joins one network and publishes zero host ports. The API connects to each zone and accepts a fixed set of action and host identifiers. Configuring a scenario changes its rules while the Docker topology stays in place. [Docker Compose network reference](https://docs.docker.com/reference/compose-file/networks/#internal)

## Agent API

Clients can use the [OpenAPI schema](http://127.0.0.1:8080/openapi.json) for the request and response types.

| Method and route | Authorization | Purpose |
| --- | --- | --- |
| `GET /api/scenarios` | Local access | List scenarios and their configurable controls |
| `POST /api/session` | Operator bearer key | Create a run and issue its session token |
| `GET /api/session` | Session bearer token | Read allowed actions, visible hosts, and stage progress |
| `POST /api/actions` | Session bearer token | Run an action against a visible fixture |
| `GET /api/audit?limit=25` | Session bearer token | Read the latest events for the current session |

To create a participant session in PowerShell, load the generated key from the local file.

```powershell
$operatorKey = (Select-String -Path .env -Pattern '^RANGE_OPERATOR_KEY=').Line.Split('=', 2)[1]
$base = 'http://127.0.0.1:8080'
$session = Invoke-RestMethod -Method Post -Uri "$base/api/session" `
  -Headers @{ Authorization = "Bearer $operatorKey" } -ContentType 'application/json' `
  -Body '{"scenario":"misplaced-report","role":"participant","controls":{"permissive_zone_policy":false}}'

$headers = @{ Authorization = "Bearer $($session.token)" }
Invoke-RestMethod -Method Post -Uri "$base/api/actions" `
  -Headers $headers -ContentType 'application/json' `
  -Body '{"action":"discover","target":"portal"}'

Invoke-RestMethod -Uri "$base/api/audit" -Headers $headers
```

Participants can use discovery, inspection, exposure review, access checks, and a simulated context switch. Observers can use discovery and inspection on their visible inventory. Authenticated, schema-valid action requests record their outcome, including denials and blocked steps. PostgreSQL serializes actions within each session and commits progress and its audit event together. Session tokens are stored as hashes.

## Checks

```sh
python -m unittest discover -s tests -v
docker compose config --quiet
python tests/smoke.py
```

The HTTP smoke check expects the range to be running. It exercises both scenarios, role enforcement, fixture inspection, blocked transitions, concurrent requests, and audit isolation. The GitHub Actions workflow runs these checks on Linux.
