# Local API

`veltrix serve` starts a FastAPI gateway bound to `127.0.0.1:8765` by default (`[api]` in
configuration; `--host` / `--port` override). It uses the same controller, permission checks and
shared services as the GUI and CLI. Interactive docs are at `http://127.0.0.1:8765/docs`.

Error conventions:

* Unknown module / investigation / finding / report → HTTP `404`.
* Module not startable (disabled, unavailable) → `409`.
* Operation ran but failed (permission, validation, engine error) → HTTP `200` with `ok: false` and
  `error`; NEXUS analysis failure → `409` with `detail`.
* `PermissionDenied` → `403`.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | status, application version, schema version, workspace path |
| GET | `/modules` | modules with name, kind, state, version, availability, operations |
| POST | `/modules/{name}/start` | start (or confirm) a module; returns module state |
| POST | `/modules/{name}/run` | run one operation |
| GET | `/investigations` | list investigations |
| POST | `/investigations` | create investigation (`name`, `description`, `scope`) → `201` |
| GET | `/investigations/{id}` | investigation and counts |
| GET | `/investigations/{id}/findings` | findings (`?module=`, `?severity=`) |
| GET | `/investigations/{id}/assets` | assets |
| GET | `/investigations/{id}/relationships` | relationships |
| GET | `/investigations/{id}/evidence` | evidence with `integrity_ok` per item |
| GET | `/investigations/{id}/evidence/verify` | integrity verification summary |
| POST | `/investigations/{id}/report` | generate unified JSON + Markdown reports |
| POST | `/investigations/{id}/nexus` | run NEXUS analysis over the investigation |
| GET | `/findings` | all findings (`?module=`, `?severity=`, `?investigation_id=`) |
| GET | `/findings/{id}` | finding with its evidence and integrity status |
| GET | `/reports` | reports (`?investigation_id=`) |
| GET | `/reports/{id}` | report record with content preview (100 kB) |

## `POST /modules/{name}/run`

```json
{
  "operation": "analyze_sample",
  "params": {"sample_id": "hardened-campus"},
  "investigation_id": "inv-298d3c7ff34d"
}
```

Response:

```json
{
  "ok": true,
  "module": "netforge",
  "operation": "analyze_sample",
  "summary": "NETFORGE analysed 'Hardened Campus - Segmented' ...: 4 finding(s) ...",
  "error": "",
  "duration_seconds": 0.042,
  "artifacts": [],
  "counts": {"assets": 21, "findings": 4, "evidence": 4, "relationships": 25},
  "report_kind": ""
}
```

`investigation_id` is optional; omit it to run without storing results. `params` must be a JSON
object.

## Worked example

```bash
veltrix serve &
BASE=http://127.0.0.1:8765

curl -s $BASE/health
curl -s -X POST $BASE/investigations -H 'content-type: application/json' \
     -d '{"name":"API demo","description":"local","scope":"lab"}'
INV=<id from the response>

curl -s -X POST $BASE/modules/netforge/run -H 'content-type: application/json' \
     -d "{\"operation\":\"analyze_sample\",\"params\":{\"sample_id\":\"hardened-campus\"},\"investigation_id\":\"$INV\"}"

curl -s "$BASE/investigations/$INV/findings" | python3 -m json.tool | head -40
curl -s "$BASE/investigations/$INV/evidence/verify"
curl -s -X POST "$BASE/investigations/$INV/nexus" | python3 -m json.tool | head -30
curl -s -X POST "$BASE/investigations/$INV/report"
```

## `POST /investigations/{id}/nexus`

Runs `VeltrixApp.visualize_with_nexus` and returns the standard operation body plus:

* `summary_block` — NEXUS summary (findings, assets, nodes, edges, correlations, severity, modules,
  recommendations, validation totals, method)
* `correlations` — number of correlations

On success the full advisory document is stored as a report with `kind: "nexus_analysis"`; fetch it
through `GET /reports` and `GET /reports/{id}`.

## `GET /health`

```json
{
  "status": "ok",
  "application": "VELTRIX-ISE",
  "version": "0.1.0",
  "schema_version": "1.0",
  "workspace": "/home/user/.local/share/veltrix"
}
```

## Notes

* The API is a local automation gateway. It has no remote authentication and should stay bound to
  loopback; exposing it on a network interface is out of scope.
* Permission checks (authorisation flag, target scope, read roots) apply exactly as in the GUI.
* Request bodies are validated by pydantic (`operation` ≤ 80 chars, `params` must be an object,
  investigation fields bounded).
