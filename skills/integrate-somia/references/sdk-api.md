# Somia SDK API reference

Documented against SDK version **0.1.0a6** (`pip install somia --pre`).
If the installed package differs, prefer `inspect.signature(...)` on the
installed symbols over this file, and check "Feature availability" below.

**Rule:** Never invent imports, parameters, or method names.

## Feature availability

Check the installed version first (`python -c "import somia; print(somia.__version__)"`).
If a feature the user needs is newer than the installed SDK, propose upgrading
(`pip install -U somia --pre`) instead of emulating it by hand.

| Feature | Minimum SDK |
| --- | --- |
| `start_run`, typed spans, `log_trace`, `SomiaCallbackHandler`, `client.eval` (local / server), feedback | `0.1.0a4` |
| `workspace_id` / `SOMIA_WORKSPACE_ID`, `link_child_pipeline_run` + `caller_*`, eval `mapping_input` / `input_fields` / `runs=` | `0.1.0a5` |
| Everything else in this skill: `log_traces`, `import_traces_from_file`, `ApiError.code` / `hint` / `field`, `ConflictError`, `SOMIA_TEST_RUN`, `somia verify` (with `--discard` and its "Somia received" check), `SOMIA_PROFILE_ID` / `SOMIA_DATASET_ID` fallback in `client.eval`, `start_run(background=True)`, `SOMIA_BACKGROUND_SUBMIT`, `somia.flush()`, `somia eval` (with `--fail-under`), `client.logging`, `client.incidents`, `client.audits`, `client.traces.search` / `iter_search` / `metadata_keys` / `details`, `client.evaluations`, `client.analytics`, `revision_note` / `expected_version` on criteria and profiles, `versions()`, `restore_version()`, profile `pins` / `production_targets` / `pass_thresholds` | `0.1.0a6` |

## Package and imports

```python
import somia                     # somia.flush(), somia.__version__
from somia import (
    SomiaClient,
    SomiaTrace,
    Span,
    start_run,
    node_span,
    llm_span,
    tool_span,
    link_child_pipeline_run,
    clip_text,
    flush,
    ApiError,
    ConflictError,
)
from somia.integrations import SomiaCallbackHandler  # requires somia[langgraph]
```

Optional extras:

```bash
pip install somia --pre
pip install "somia[langgraph]"   # langchain-core for SomiaCallbackHandler
```

Requires Python `>=3.11`.

## Identifiers

| Name | Shape | APIs |
| --- | --- | --- |
| `agent_slug` | `str` | `log_trace`, `log_traces`, `import_traces_from_file`, `SomiaCallbackHandler`, local eval (wire) |
| `agent_id` | `int` (pipeline) or `str` (slug for local eval arg) | `sessions.*`, `client.eval` |

## `SomiaClient`

```python
SomiaClient(
    *,
    base_url: str,
    api_key: str,
    timeout: float = 60.0,
    retries: int = 2,
    retry_backoff_seconds: float = 0.5,
)
```

Context manager supported: `with SomiaClient(...) as client:`.

```python
SomiaClient.from_env(
    *,
    api_key: str | None = None,       # else SOMIA_API_KEY
    base_url: str | None = None,      # else SOMIA_BASE_URL or platform default
    timeout: float = 60.0,
    retries: int = 2,
    retry_backoff_seconds: float = 0.5,
)
```

Raises `RuntimeError` if no API key is available.

Call `client.close()` when not using a context manager.

### `client.log_trace` — external agent monitoring

```python
client.log_trace(
    *,
    agent_slug: str,
    workspace_id: int | None = None, # required unless SOMIA_WORKSPACE_ID
    input: Any = None,               # prefer JSON-serializable dict
    output: Any = None,              # prefer JSON-serializable dict
    trace: dict | None = None,       # ALWAYS SomiaTrace(...).to_dict() — never the object
    agent_version: str | None = None,
    status: str = "SUCCESS",         # "SUCCESS" | "FAILED"  (run-level only)
    latency_ms: float | None = None,
    tokens: dict | None = None,      # see token shapes below
    tags: list[str] | None = None,   # user-defined tags (filterable)
    environment: str | None = None,  # e.g. dev/staging/prod
    end_user_id: str | None = None,  # your own end-user identifier
    occurred_at: str | datetime | None = None,  # event time (ISO-8601)
    metadata: dict | None = None,    # arbitrary key/value properties
    session_id: str | None = None,   # conversation/session key (group turns)
    idempotency_key: str | None = None,
    caller_pipeline_id: int | None = None,   # composition: see monitoring.md
    caller_agent_slug: str | None = None,
    caller_run_id: str | None = None,
    caller_span_id: str | None = None,
) -> dict  # run_id, trace_id, pipeline_id, agent_slug, created_at
```

Wire: `POST /v1/external/runs`. `log_trace` is always synchronous (it waits for
Somia and raises on errors); only `start_run` and the LangGraph handler send in
the background.

Return keys used by follow-up feedback / backfill scripts:

| Key | Use |
| --- | --- |
| `run_id` | Dashboard / idempotent bookkeeping |
| `trace_id` | Required for `client.traces.feedback.create(...)` |

On an idempotent replay (same `idempotency_key`), `trace_id` may be absent —
do not create feedback again in that case. See `references/historical-upload.md`.

Session semantics:

- Use `session_id` to group multiple turns/traces under one conversation run.
- If omitted, each `log_trace` is treated as a new run boundary.
- Keep `idempotency_key` unique per turn/retry event; do not reuse it across
  different turns.

There is **no** context-manager or decorator wrapper for runs. Build a
`SomiaTrace`, run the agent, then call `log_trace` with `trace=trace.to_dict()`.

`client.log_run(...)` remains as a deprecated alias to `client.log_trace(...)`.

Required by the API: `input` always; `output` unless `status="FAILED"`;
`status` is `SUCCESS` or `FAILED` (case-insensitive). Otherwise the call raises
`UnprocessableEntityError` with a `code` (see "Errors"). `trace` is optional.

With `SOMIA_TEST_RUN` truthy, `somia:test` is merged into `tags` (deduped,
order kept). `log_traces` does the same for each trace dict.


### `client.log_traces` — log a collection of traces from Python rows

```python
client.log_traces(
    *,
    agent_slug: str,
    traces: list[dict],              # JSON-array rows to import
    workspace_id: int | None = None, # required unless SOMIA_WORKSPACE_ID
    filename: str | None = None,     # optional parser hint, e.g. "traces.json"
) -> dict
```

Wire: `POST /v1/external/runs/import` (JSON body field `traces`).

Returns import report keys:
`imported_count`, `skipped_duplicates`, `rejected_count`, `accepted_count`,
`rows`, `total_row_reports`.


### `client.import_traces_from_file` — import traces from JSON/JSONL/CSV file

```python
client.import_traces_from_file(
    *,
    agent_slug: str,
    file_path: str | os.PathLike[str], # .json / .jsonl / .csv
    workspace_id: int | None = None,   # required unless SOMIA_WORKSPACE_ID
) -> dict
```

Wire: `POST /v1/external/runs/import` (multipart form with `file` upload).

Raises:
- `FileNotFoundError` when `file_path` does not exist.
- `BadRequestError` on validation/format/security errors (`invalid_format`,
  `file_too_large`, `security_error`, `could_not_import`).

Prefer `log_traces` / `import_traces_from_file` for backfills. Use per-row `log_trace` only
when you need immediate `trace_id` follow-up actions (for example feedback
attachment per imported row).

#### Run payload vs trace (two layers)

| Layer | Fields | Purpose |
| --- | --- | --- |
| Run record | `input`, `output`, `status`, `latency_ms`, `tokens`, `metadata` | What the dashboard shows for the run |
| Trace tree | `trace` (`sdk-1.0` dict) | Span graph, nodes, LLM/tool detail |

Hard rules:

1. Always set top-level `input` / `output` when you care about the run card.
   Putting I/O only inside spans is not enough for the run record.
2. Prefer **dicts**. Non-dicts are stored as `{"value": <payload>}` server-side.
3. Values must be **JSON-serializable** (dump Pydantic / LangChain objects first).
4. `trace=` must be a **dict** from `SomiaTrace.to_dict()`, never a `SomiaTrace`
   instance.
5. Status vocabularies differ (do not mix):
   - `log_trace(status=...)` → `"SUCCESS"` | `"FAILED"`
   - `trace.finish(status=...)` / span `status` → `"OK"` | `"ERROR"`

#### Token shapes (do not mix)

```text
# Top-level log_trace(tokens=...)
{"prompt": 10, "completion": 5, "total": 15}

# Inside span.attributes["usage"] (Span.set_usage)
{"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
```

### `client.eval` — evaluation

```python
client.eval(
    *,
    agent_id: str | int,
    profile_id: str | None = None,    # else SOMIA_PROFILE_ID (required one way or the other)
    agent_fn: Callable[[Any], Any] | None = None,  # sync only
    dataset_id: str | None = None,    # else SOMIA_DATASET_ID
    set_ids: list[str] | None = None, # wins over either dataset_id source
    agent_version: str | None = None,
    pipeline_version_id: int | None = None,
    max_workers: int | None = None,   # local eval only; default 4
    mapping_input: dict | None = None,    # local only
    input_fields: list | None = None,     # local only
    force: bool = True,                   # local only: skip unresolved required fields
    runs: list[dict] | None = None,       # ad-hoc: already-produced {input, output} rows
) -> EvalRunResult
```

| Mode | Required | Behavior |
| --- | --- | --- |
| Local (external agent) | `agent_fn`, dataset (arg or env), `agent_id` as slug string | Runs `agent_fn` in-process; submits outputs |
| Ad-hoc | `runs=[...]`, no `agent_fn` / `set_ids` | Submits the rows as-is for scoring |
| Server (hosted pipeline) | no `agent_fn` / `runs`; `set_ids` or dataset (arg or env); `agent_id` as pipeline id | Platform executes the pipeline |

Mode is chosen in that order: `runs` → `agent_fn` → server. With
`SOMIA_DATASET_ID` set, an ad-hoc eval also sends that dataset id, and a call
with neither `runs` nor `agent_fn` becomes a **server** eval of that set — pass
arguments explicitly when the env may be set.

`max_workers` is optional and **local-only**: it caps in-process `ThreadPoolExecutor`
concurrency when calling `agent_fn`. It is never sent to the platform. Omit it
unless you need to tune local load / rate limits. Passing it on a server eval
raises `ValueError`.

```python
result = client.eval(...)
result.wait(timeout=600.0, poll_interval=3.0)
# result.status, overall_score, processed_examples, failed_examples, results, ...
```

`agent_fn` must be a **sync** `Callable[[Any], Any]` returning JSON-serializable
output. Wrap async agents yourself.

### Hosted sessions (optional mode)

```python
client.sessions.create_session(agent_id: int, *, input_data=None, stream=False,
    pipeline_version="production", trace_enabled=False, test=False,
    tags=None, environment=None, end_user_id=None, metadata=None)
client.sessions.interact_session(agent_id: int, session_id: str, *, ...)
client.sessions.run(agent_id: int, *, session_id=None, ...)  # create or continue
```

`agent_id` here is a **numeric** internal pipeline id. Not for external monitoring.

Streaming returns an iterator of `StreamEvent` when `stream=True`.

### `client.traces.feedback` — feedback on a trace

Use after `log_trace` (or for an existing `trace_id`). Full playbook:
`references/feedback.md`. Historical / batch: `references/historical-upload.md`.

```python
from somia import Feedback  # optional; methods return Feedback models

client.traces.feedback.create(
    trace_id: str,
    *,
    feedback: str,
    ground_truth: str | None = None,
    status: str | None = "PENDING",   # "PENDING" | "DRAFT" | "APPROVED"
) -> Feedback

client.traces.feedback.update(
    feedback_id: str,
    *,
    feedback=...,           # optional
    ground_truth=...,       # optional
    status=...,             # optional
    score=...,              # optional int — set scores HERE, not on create
    score_type=...,         # "boolean" | "score_1_5"
) -> Feedback

client.traces.feedback.get(feedback_id: str) -> Feedback
client.traces.feedback.list(trace_id: str, *, page: int = 1, per_page: int = 50)
client.traces.feedback.delete(feedback_id: str) -> None
```

Score contract:

| `score_type` | Allowed `score` |
| --- | --- |
| `boolean` | `0` or `1` (int, not bool) |
| `score_1_5` | `1` … `5` |

`create` accepts only `feedback` / `ground_truth` / `status`. Always `update`
to attach scores.

Related (when the user asks): `client.traces.get`, `client.traces.review`,
`client.traces.update_labels`, `client.traces.list(session_id)`,
`client.traces.delete`. To find traces by filters use `client.traces.search` /
`iter_search` (below).

`start_run` does not return a `trace_id`. When a live integration must attach
feedback right after the run, use `client.log_trace` on that path (it returns
`trace_id`), or find the trace later with `client.traces.search`.

### Data and operations namespaces (when the user asks)

Usage patterns and rules: `references/platform-data.md`. Agent-level methods
take `pipeline_id: int | None = None` positionally, **or** keyword
`agent_slug=` + `workspace_id=` (defaulting to `SOMIA_AGENT_SLUG` /
`SOMIA_WORKSPACE_ID`). Shown below as `<agent>`.

```python
# Logging health
client.logging.status(<agent>, since=None) -> LoggingStatus      # latest_test, rejections
client.logging.discard_tests(trace_ids, <agent>) -> DiscardTestsResult

# Traces and evaluation results
client.traces.search(<agent>, tags=None, environment=None, end_user_id=None, version=None,
    status=None, occurred_from=None, occurred_to=None, metadata=None, feedback_score=None,
    min_eval_score=None, max_eval_score=None, search=None, page=1, per_page=50) -> Page[Trace]
client.traces.iter_search(<agent>, per_page=100, **filters) -> Iterator[Trace]
client.traces.metadata_keys(<agent>, limit=100) -> list[str]
client.traces.details(trace_ids) -> list[TraceDetail]           # online_evaluation, feedback, errors
client.evaluations.list_runs(<agent>, status="finished", profile_id=None, page=1, per_page=20)
client.evaluations.iter_runs(<agent>, status="finished", profile_id=None, per_page=50)
client.evaluations.get_run(eval_run_id) -> EvalRun               # results[*].criterion_results

# Production numbers; filters: date_from, date_to, version, environment,
# user, feedback_score, trace_status, min_eval_score, max_eval_score
client.analytics.quality_stats(<agent>, group_by=None, time_bucket="week",
    compare_previous=False, threshold=None, **filters)
client.analytics.feedback_stats(<agent>, group_by=None, time_bucket="week", compare_previous=False, **filters)
client.analytics.runtime_error_stats(<agent>, group_by=None, time_bucket="week", compare_previous=False, **filters)
client.analytics.feedback(<agent>, query=None, page=1, per_page=20, **filters)
client.analytics.iter_feedback(<agent>, query=None, per_page=50, **filters)

# Incidents and trace flags
client.incidents.list(<agent>, status=None, owner_id=None, search=None, page=1, per_page=25)
client.incidents.iter_all(<agent>, status=None, owner_id=None, search=None, per_page=100)
client.incidents.list_open(<agent>) / people(<agent>)
client.incidents.create(*, title, owner_id, trace_ids=None, sample_ids=None, observed=None,
    expected=None, next_action=None, <agent>) -> IncidentChange   # .incident, .results
client.incidents.get(id) / update(id, title=, observed=, expected=, cause=, next_action=,
    due_date=, owner_id=) / add_traces(id, trace_ids) / remove_trace(id, trace_id)
client.incidents.start(id) / resolve(id, *, note) / reopen(id)
client.incidents.flag_traces(trace_ids, *, assignee_id, note=None, <agent>)
client.incidents.unflag_traces(trace_ids, <agent>) / trace_review(trace_id, <agent>)

# Production audits
client.audits.preview(*, from_at, to_at, pipeline_version_ids=None, agent_versions=None,
    environments=None, metadata=None, <agent>)
client.audits.create(*, from_at, to_at, eval_profile_id, name=None, review_size=None,
    reviewers=None, period_type=None, pipeline_version_ids=None, agent_versions=None,
    environments=None, metadata=None, idempotency_key=None, start=False, <agent>)
client.audits.list(<agent>, lifecycle=None) / reviewer_candidates(<agent>) / get(id)
client.audits.start(id) / close(id) / create_revision(id) / retry_judging(id)
client.audits.wait_until_judged(id, *, timeout=600.0, poll_interval=5.0)
client.audits.late_runs(id) / set_reviewers(id, reviewer_ids) / assignments(id, reviewer=None)
client.audits.reassign(id, sample_ids, *, reviewer_id) / add_review_round(id, size, idempotency_key=None)
client.audits.report(id) / evidence(id)

# Criterion and profile versions
client.criteria.update(criterion_id, ..., revision_note=None, expected_version=None)
client.criteria.versions(criterion_id) -> CriterionVersionHistory   # .versions (newest first), .latest_version
client.criteria.restore_version(criterion_id, version_id, *, revision_note, expected_version=None)
client.eval_profiles.update(profile_id, ..., pins=, production_targets=, pass_thresholds=,
    revision_note=None, expected_version=None)
client.eval_profiles.set_criteria(profile_id, criterion_ids, *, pins=None, revision_note=None,
    expected_version=None)
client.eval_profiles.versions(profile_id) -> ProfileVersionHistory
```

### Other client attributes (out of default integrate)

`validation_sets`, `knowledge_bases`, `documents`, `workspaces`, `pipelines`,
and the create / delete methods of `criteria` and `eval_profiles` exist on
`SomiaClient` but are **not** part of the default monitoring integration. Use
them only when the user explicitly asks to manage those platform resources via
the API.

`client.traces.feedback` **is** in scope when the user asks for feedback or
historical upload.

## `start_run` / typed spans

Preferred manual monitoring path (no `langchain-core`). Fail-open. Nested
`start_run` does not submit a second root run.

```python
from somia import start_run, node_span, llm_span, tool_span, clip_text

run = start_run(
    input,
    *,
    client: SomiaClient | None = None,          # else SomiaClient.from_env()
    agent_slug: str | None = None,              # else SOMIA_AGENT_SLUG / SOMIA_AGENT_ID
    agent_version: str | None = None,           # else SOMIA_AGENT_VERSION
    input_mapper: Callable[[Any], Any] | None = None,
    output_mapper: Callable[[Any], Any] | None = None,
    end_user_id: str | None = None,
    session_id: str | None = None,
    tags: list[str] | None = None,
    metadata: dict | None = None,
    root_span_name: str = "agent",
    environment: str | None = None,             # else SOMIA_ENVIRONMENT
    workspace_id: int | None = None,            # else SOMIA_WORKSPACE_ID (skips upload if neither)
    caller_pipeline_id: int | None = None,      # composition: see monitoring.md
    caller_agent_slug: str | None = None,
    caller_run_id: str | None = None,
    caller_span_id: str | None = None,
    background: bool | None = None,             # else SOMIA_BACKGROUND_SUBMIT (default off)
)

run.submit_success(output=None, *, tokens: dict | None = None) -> None
run.submit_failure(error, output=None, *, tokens: dict | None = None) -> None
run.discard() -> None   # close without log_trace

with node_span(name: str, *, inputs: dict | None = None) as span:
    ...
with llm_span(
    name: str | None = None,
    *,
    provider: str | None = None,
    model: str | None = None,
    parameters: dict | None = None,
    inputs: dict | None = None,
) as span:
    ...
with tool_span(name: str, *, inputs: dict | None = None) as span:
    ...

clip_text(text, limit: int = 2000)  # truncate strings for payloads
```

Honors `SOMIA_MONITORING_ENABLED` (default on). Span helpers no-op when no run
is active. `node_span` sets `node_id`. Exceptions inside a span mark it `ERROR`.
Call `span.finish(outputs=...)` when you want outputs; otherwise the span
auto-finishes.

Do **not** also attach `SomiaCallbackHandler` on the same execution path.

`link_child_pipeline_run(run_id: str, *, pipeline_id: int | None = None,
pipeline_version_id: int | None = None)` — call inside the parent span that
made the child call. See `references/monitoring.md` → "Composing agents".

### Background delivery and `somia.flush()`

```python
run = start_run(payload, background=True)   # or SOMIA_BACKGROUND_SUBMIT=true
run.submit_success(output=answer)           # returns at once; sent from a thread

somia.flush(timeout: float | None = None) -> bool   # True when nothing is pending
```

- Default (`background` off): `submit_success` / `submit_failure` wait until
  Somia received the run (still fail-open: errors become warnings).
- Background: the submit returns immediately. Pending runs are sent at normal
  interpreter exit (waiting up to 5 s). Processes that are frozen or killed
  instead of exiting (AWS Lambda, Cloud Run, Cloud Functions, Celery / RQ
  tasks, short scripts, notebooks cells you rely on) **must** call
  `somia.flush(timeout=...)` before returning. A timeout logs a warning on the
  `somia` logger and returns `False`.
- Inside a local `client.eval()` runs are always sent inline (the eval needs
  each trace id), whatever `background` says.
- `somia.flush()` covers `start_run`. The LangGraph handler has its own queue:
  call `handler.flush()`.

## `SomiaTrace` / `Span`

### Lifecycle

```python
trace = SomiaTrace().start()
with trace.span(name="agent", kind="agent", inputs={"q": "hello"}) as span:
    span.finish(outputs={"answer": "hi"})
    # raised inside `with`: span is marked ERROR automatically
trace.finish(status="OK")  # or "ERROR"
payload = trace.to_dict()  # MUST pass this dict to log_trace(trace=...)
```

### `to_dict()` shape (`sdk-1.0`)

```text
{
  "version": "sdk-1.0",
  "trace_id": "<uuid>",
  "started_at_iso": "<iso8601>",
  "finished_at_iso": "<iso8601>",
  "status": "OK" | "ERROR",
  "spans": [ { span... }, ... ]
}
```

Each span:

```text
{
  "span_id": "<uuid>",
  "parent_span_id": "<uuid>" | null,   # null = root candidate
  "kind": "agent" | "node" | "llm" | "tool" | "internal",
  "name": "<string>",
  "started_at_iso": "<iso8601>",
  "finished_at_iso": "<iso8601>",
  "status": "OK" | "ERROR",
  "inputs": <json> | omitted,
  "outputs": <json> | omitted,
  "attributes": { ... },
  "error": "<string>" | omitted
}
```

An empty `spans` list yields a near-empty converted trace on the server. Always
include at least one finished root span for useful UI, or accept run-only I/O.

### Span kinds

| Kind | Role | Notes |
| --- | --- | --- |
| `agent` | Root of a manual run | Prefer exactly one parentless `kind="agent"` mirroring top-level I/O |
| `node` | Graph step | **Requires** `span.set_node_id("...")`. Without `node_id`, converter drops it |
| `llm` | Model call | Use `set_llm_metadata(provider=..., model=..., parameters=...)` and `set_usage(...)` |
| `tool` | Tool call | Name = tool name; parent should be the node/agent that invoked it |
| `internal` | Framework noise | Often filtered unless it is the root |

Helpers: `set_node_id`, `set_llm_metadata`, `set_usage`, `set_error`, `finish`.

Children must set `parent_span_id` to the parent span's `span_id` (use nested
`trace.span(..., parent_span_id=parent.span_id)`).

## `SomiaCallbackHandler`

```python
from somia.integrations import SomiaCallbackHandler

SomiaCallbackHandler(
    *,
    client: SomiaClient,
    agent_slug: str,
    agent_version: str | None = None,
    metadata: dict | None = None,
    tags: list[str] | None = None,
    environment: str | None = None,
    workspace_id: int | None = None,          # else SOMIA_WORKSPACE_ID (required)
    end_user_id: str | None = None,
    occurred_at: str | datetime | None = None,
    session_id: str | None = None,
    session_id_mapper: Callable[[dict], str | None] | None = None,
    root_input_mapper: Callable[[Any], Any] | None = None,
    root_output_mapper: Callable[[Any], Any] | None = None,
    scrub: Callable[[Any], Any] | None = None,  # redact every payload before sending
    raise_on_submit_error: bool = False,
    debug: bool = False,
)

handler.flush(timeout: float | None = None) -> None
```

- Requires `pip install "somia[langgraph]"`.
- `raise_error = False` — monitoring failures do not fail the agent.
- On root chain end/error, submits via `client.log_trace` on a background
  thread. Call `handler.flush(timeout=...)` before the process is frozen or
  exits, and **before closing the `SomiaClient` it uses** — closing the client
  first drops pending runs. `somia.flush()` does not cover the handler.
- `raise_on_submit_error=True` makes `flush()` raise (`TimeoutError` /
  `RuntimeError`) instead of warning — for tests and scripts only, never in a
  service.
- `scrub` receives each JSON-safe payload (inputs, outputs, span data) and
  returns the redacted version; if it raises, the unsanitized payload is sent
  and a warning logged. Use it for PII redaction
  (`references/privacy-and-security.md`).
- There is no `ignore_nodes` parameter; do not invent one.
- **Do not** also call `log_trace` for the same graph invocation.
- Holds mutable per-run state; prefer a fresh handler per concurrent invoke when
  runs may overlap.
- Session grouping options:
  - `session_id`: force one conversation id for every handler submission.
  - `session_id_mapper`: derive session id from callback context (metadata/kwargs).
  - If both are omitted, handler falls back to metadata keys such as
    `session_id` / `thread_id` / `conversation_id` when available.

Pass via LangGraph/LangChain config (always **merge** existing callbacks):

```python
config = {**(config or {}), "callbacks": [*(config or {}).get("callbacks") or [], handler]}
graph.invoke(inputs, config=config)
```

## Errors

Catch from `somia`:

- `BadRequestError`, `UnprocessableEntityError` (HTTP 422, subclass of
  `BadRequestError`), `AuthError`, `PermissionDeniedError`, `NotFoundError`
- `ConflictError` (HTTP 409) — the resource's state does not allow the action
  (resolved incident, audit lifecycle, stale `expected_version`)
- `RateLimitError`, `ServiceUnavailableError`, `ServerError`
- `TransportError`, `StreamParseError`
- Base: `SomiaError`, `ApiError`

Every `ApiError` exposes:

| Attribute | Type | Notes |
| --- | --- | --- |
| `status_code` | `int` | HTTP status |
| `message` | `str` | Human-readable reason |
| `code` | `str \| None` | Machine code, e.g. `missing_output`, `workspace_not_found` (see `references/troubleshooting.md` → "API errors") |
| `hint` | `str \| None` | Actionable fix suggested by the API |
| `field` | `str \| None` | Offending request field, when known |
| `response_body` | `Any` | Raw (truncated) body |

`str(err)` → `"HTTP 422 missing_output: Output is required for SUCCESS runs. Hint: ..."`
(the code and hint parts are omitted when the API does not send them).

```python
from somia import ApiError

try:
    client.log_trace(agent_slug="support-bot", input={"q": "hi"}, output={"a": "ok"})
except ApiError as exc:
    print(exc.code, exc.message, exc.hint)
```

`start_run` / `SomiaCallbackHandler` stay fail-open: they never raise, and log a
warning `Somia rejected run (<code>): <message> Hint: <hint>` on the `somia`
logger instead.

## CLI — `somia verify`

Installed with the package (`[project.scripts]`, `0.1.0a6`+); check with
`somia --help`.

```bash
somia verify [--agent-slug S] [--workspace-id N] [--environment E] [--agent-version V] [--discard]
```

- Defaults come from `SOMIA_AGENT_SLUG`, `SOMIA_WORKSPACE_ID`,
  `SOMIA_ENVIRONMENT`, `SOMIA_AGENT_VERSION`; credentials from `SOMIA_API_KEY`
  / `SOMIA_BASE_URL`.
- Sends one sample execution tagged `somia:test` (input
  `{"question": "Somia connection check"}`, output `{"answer": "ok"}`, metadata
  `{"source": "somia verify"}`) via `POST /v1/external/runs`.
- Prints the destination (API host, workspace id, agent slug, environment,
  version), then `run_id` / `trace_id`.
- Then prints **"Somia received"**: whether input, output,
  metadata and trace were stored, and which online-eval criteria are skipped
  without a trace. `verify` never sends a trace, so "Trace: no" is expected —
  the agent's own `SOMIA_TEST_RUN=true` execution is what proves the trace.
- `--discard` deletes the test execution after checking it.
- Exit codes: `0` accepted; `1` API error (prints code, message, hint) or
  network failure; `2` missing / invalid configuration. The "Somia received"
  check never changes the exit code.

## CLI — `somia eval` (CI gate, `0.1.0a6`+)

```bash
somia eval --agent package.module:function [--dataset ID] [--profile ID] [--agent-slug S]
           [--agent-version V] [--fail-under SCORE] [--max-workers N] [--timeout SECONDS]
           [--json PATH]
```

- `--agent` (required): the sync agent function as `package.module:function`,
  imported from the current directory and called with each example's input —
  the same contract as `agent_fn` in `client.eval`.
- `--dataset`, `--profile`, `--agent-slug`, `--agent-version` default to
  `SOMIA_DATASET_ID`, `SOMIA_PROFILE_ID`, `SOMIA_AGENT_SLUG`,
  `SOMIA_AGENT_VERSION`. `--timeout` defaults to 1800 s; `--max-workers` to 4.
- `--fail-under`: exit `1` when the overall score (as shown in Validate) is
  below it.
- `--json PATH`: also write the full result for CI artifacts.
- Exit codes: `0` passed; `1` below the threshold, run failed, Somia refused
  it, or the judge scored none of the examples (reasons printed);
  `2` missing configuration or an agent that cannot be loaded.
- No mapping flags: if dataset fields differ from the agent's, point `--agent`
  at a small adapter function in the repo.

## Environment variables

| Variable | Required | Default / notes |
| --- | --- | --- |
| `SOMIA_API_KEY` | yes | — |
| `SOMIA_BASE_URL` | no | `https://platform.somiasolutions.com/api` |
| `SOMIA_WORKSPACE_ID` | for monitoring | integer workspace id (or pass `workspace_id=`) |
| `SOMIA_AGENT_SLUG` | for monitoring | preferred external slug |
| `SOMIA_AGENT_ID` | legacy | alias for slug in some projects |
| `SOMIA_AGENT_VERSION` | no | version string; read by `start_run` and `somia verify` |
| `SOMIA_ENVIRONMENT` | no | environment label (e.g. `production`); read by `start_run` and `somia verify` — pass `environment=` to `log_trace` / `SomiaCallbackHandler` |
| `SOMIA_MONITORING_ENABLED` | no | `"true"` / `"false"` (default on; `start_run` only) |
| `SOMIA_TEST_RUN` | no | truthy (`1`/`true`/`yes`/`on`) → `somia:test` tag merged into every run from `log_trace`, `log_traces`, `start_run`, `SomiaCallbackHandler`. Setup/debug only |
| `SOMIA_DEBUG` | no | truthy → SDK warnings include stack traces |
| `SOMIA_BACKGROUND_SUBMIT` | no | truthy → `start_run` sends runs from a background thread (call `somia.flush()` in serverless / workers) |
| `SOMIA_DATASET_ID` | for local eval / `somia eval` | default validation set UUID for `client.eval` and `somia eval` |
| `SOMIA_PROFILE_ID` | for eval / `somia eval` | default evaluation profile UUID for `client.eval` and `somia eval` |
