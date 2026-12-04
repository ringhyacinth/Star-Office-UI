# event-ingest Specification

## Purpose

How agents tell the Lodge what they are doing: one ingest door, `POST /events`, with the
schema in `backend/schemas/event_v1.json` (ADR-035) and the debug reads beside it. Code:
`backend/app.py`, `backend/event_schema.py`, `backend/sanitize.py`, `backend/ingest_auth.py`.

## Requirements

### Requirement: One versioned event envelope
`POST /events` SHALL accept a JSON object with `version` (exactly 1), `agent`, `event_type`,
`timestamp` (ISO 8601, normalised to UTC) and `payload` (an object), answer 201 with
`{"ok": true}` on success, and answer 400 with `{"ok": false, "error": "<field to fix>"}` otherwise.
Extra top-level fields MUST be accepted, so newer reporters keep working.

#### Scenario: A valid event
- **WHEN** a reporter posts `{"version":1,"agent":"claude","event_type":"tool_call","timestamp":"2026-10-16T12:00:00Z","payload":{"tool":"Edit","status":"ok"}}`
- **THEN** the backend answers 201 with `{"ok": true}` and the event appears in the feed

#### Scenario: A wrong version
- **WHEN** a reporter posts an event with `"version": 2`
- **THEN** the backend answers 400 and the error names the `version` field

### Requirement: Event types are open
`event_type` SHALL NOT be a whitelist: an unknown type MUST be stored as sent and mapped by the
renderer to a sensible activity. The types in use are `session_start`, `session_end`,
`tool_call`, `file_edit`, `command_run`, `code_completion`, `state_change`, `background_start` and
`background_end`.

#### Scenario: A new event type
- **WHEN** a reporter posts an event with `event_type` `git_commit`
- **THEN** it is stored without any schema change and the character shows it as thinking

### Requirement: Per-agent tokens lock the door
When ingest tokens are on (always on the ingest face) the door SHALL check
`Authorization: Bearer <token>` before the body: a missing or unknown token MUST get 401, a token
over its rate MUST get 429 with `Retry-After`, and a token used for another agent's envelope MUST
get 403 with nothing written.

#### Scenario: Spoofing another agent
- **WHEN** agent A's token posts an event whose `agent` is B
- **THEN** the backend answers 403 and stores nothing

### Requirement: Sanitise at the door
The backend SHALL store only the safe projection of a payload (`backend/sanitize.py`), never the
raw one: a command keeps its program and one allow-listed subcommand, a path keeps its basename,
free text, outputs, errors and session ids are dropped, and every value is capped at 120
characters. The payload as posted MUST be at most 65536 bytes.

#### Scenario: A full command line
- **WHEN** a reporter posts a `command_run` whose command is `git push origin secret-branch --force`
- **THEN** the stored payload keeps `git push` and drops the arguments

### Requirement: Debug feed reads
`GET /events/recent` SHALL return the newest events first as `{id, agent, event_type, payload,
created_at}` (`limit` default 50, capped at 200; optional `agent`, `event_type`, `since`), and
`GET /events/agents` SHALL list the agents seen with their `room`. Neither MUST exist on the public face.

#### Scenario: Reading the feed with a limit
- **WHEN** a client asks `GET /events/recent?limit=500` on the dev or ingest face
- **THEN** it receives at most 200 events, newest first
