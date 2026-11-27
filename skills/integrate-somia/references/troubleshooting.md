# Troubleshooting

## Import errors

| Symptom | Fix |
| --- | --- |
| `ModuleNotFoundError: somia` | `pip install somia --pre` (or pin) and sync lockfile |
| `SomiaCallbackHandler` ImportError / None | `pip install "somia[langgraph]" --pre` |
| Wrong Python | Use `>=3.11` |

## Auth and config

| Symptom | Fix |
| --- | --- |
| `AuthError` / 401 | Check `SOMIA_API_KEY` |
| `ValueError: workspace_id is required` | Set `SOMIA_WORKSPACE_ID` (integer), or pass `workspace_id` explicitly to monitoring APIs |
| `ValueError: SOMIA_WORKSPACE_ID must be an integer` | Use an integer value for `SOMIA_WORKSPACE_ID` (for example `7`) |
| Monitoring silently skipped | Ensure `SOMIA_AGENT_SLUG` (or legacy `SOMIA_AGENT_ID`) and API key; check `SOMIA_MONITORING_ENABLED`; look for `Somia monitoring skipped` / `Somia rejected run` warnings on the `somia` logger |
| Wrong environment | Confirm `SOMIA_BASE_URL` |

## API errors

Monitoring is **fail-open**: `start_run` and `SomiaCallbackHandler` never raise
when Somia rejects a run. The rejection shows up in two places:

- the app logs, as one warning on the `somia` logger, e.g.
  `Somia rejected run (missing_output): Output is required for SUCCESS runs. Hint: ...`
  (set `SOMIA_DEBUG=true` to add stack traces);
- the Somia setup wizard (**Monitor → Set up logging**), which lists rejected
  attempts with the fix;
- from code: `client.logging.status().rejections` (last 24 h by
  default, `since=` to widen), each with `code`, `message` and `hint`.

Direct `client.log_trace` calls and `somia verify` raise / print the error. Every
`ApiError` has `status_code`, `code`, `message`, `hint` and `field`; 422s are
`UnprocessableEntityError` (a `BadRequestError`). Codes returned by
`POST /v1/external/runs`:

| HTTP | `code` | Cause | Fix |
| --- | --- | --- | --- |
| 422 | `missing_input` | Run sent without input (`None`, `""`, `{}`, `[]`) | Pass the agent input: `start_run(input, ...)` / `log_trace(input=...)` |
| 422 | `missing_output` | `SUCCESS` run without output | `run.submit_success(output=...)` / `log_trace(output=...)`; use `submit_failure` / `status="FAILED"` when the agent failed |
| 422 | `invalid_status` | `status` is not `SUCCESS` / `FAILED` | Use `SUCCESS` or `FAILED` (run level); `OK` / `ERROR` are for traces and spans only |
| 422 | `invalid_environment` | Environment label not accepted | Use a short label such as `production` / `staging` in `SOMIA_ENVIRONMENT` or `environment=` |
| 422 | `invalid_tags` | `tags` is not a list of short strings | Pass `tags=["support", ...]` |
| 422 | `invalid_metadata` | `metadata` is not a JSON object | Pass a dict of JSON-serializable values |
| 422 | `invalid_end_user_id` | `end_user_id` not accepted | Pass a short string id (`str(user.id)`) |
| 422 | `missing_workspace_id` | No workspace id sent | Set `SOMIA_WORKSPACE_ID` or pass `workspace_id=` |
| 422 | `missing_agent_slug` | No agent slug sent | Set `SOMIA_AGENT_SLUG` or pass `agent_slug=` |
| 422 | `invalid_request` | Any other validation error | Read `message` and `field` |
| 404 | `workspace_not_found` | Workspace does not exist or the key cannot access it | Copy the workspace id from Somia → Monitor → Set up logging; use a key from the same organization |
| 400 | `invalid_request` | Somia could not store the run as sent | Read `message`; check `agent_version`, `session_id`, `occurred_at` |
| 401 | — | Missing / invalid / revoked API key | Fix `SOMIA_API_KEY` |

Start with `somia verify`: it prints the destination (API host, workspace,
agent slug, environment, version), the exact error, and what Somia
stored for the test execution.

Other API errors outside run logging:

| Error | Typical cause | Fix |
| --- | --- | --- |
| `ConflictError` (409) | Action not allowed in the resource's state (start a resolved incident, close an audit still judging) or `expected_version` is stale | Read `exc.message`; re-read the resource; for versions, show the user the newer version before saving again |
| `NotFoundError` (404) on incidents / audits / traces of an agent that exists | The API key's owner cannot see that agent or workspace | Use a key whose owner has access; do not switch to another agent |
| `PermissionDeniedError` (403) | Owner lacks the role (e.g. Validation edit for incidents, Evaluation edit for versions) | Ask the user to grant the role in Somia |

## Delivery (background runs)

| Symptom | Fix |
| --- | --- |
| Runs missing from a Lambda / Cloud Run / Celery deployment, but present locally | The process is frozen before the background thread sends. Call `somia.flush(timeout=5)` (start_run) or `handler.flush(timeout=5)` (LangGraph) before returning, ideally in `finally` |
| Warning `N Somia run submission(s) did not finish before flush timeout` | Somia was slow / unreachable or the timeout is too short; raise the timeout off the user path, check network egress |
| LangGraph runs lost when the script ends | The `SomiaClient` was closed (or the process exited abruptly) before the handler's queue drained — call `handler.flush()` before `client.close()` |
| Every request is slow by Somia's latency | `start_run` is inline by default; pass `background=True` (or `SOMIA_BACKGROUND_SUBMIT=true`) in services |
| `background=True` → `TypeError: unexpected keyword` | SDK older than `0.1.0a6`; upgrade |
| Runs inside `client.eval` are not backgrounded | Expected — evals always send inline because they need each trace id |

## Test runs

| Symptom | Fix |
| --- | --- |
| Runs arrive but KPIs, charts, alerts or online eval ignore them | They are tagged `somia:test` — unset `SOMIA_TEST_RUN` in production |
| Test run not in the Traces list | Expected: filter Traces by the `somia:test` tag |
| Setup wizard keeps waiting | Check the app logs for a `Somia rejected run` warning, confirm `SOMIA_TEST_RUN=true` reached the process, that workspace / slug match the wizard's destination, and that a backgrounded run was flushed. `client.logging.status()` shows the latest test and rejections |
| `somia verify` says "Trace: no" | Expected: `verify` never sends a trace. Run the agent with `SOMIA_TEST_RUN=true` to check the real trace |
| Test executions clutter Traces | `somia verify --discard`, or `client.logging.discard_tests([trace_id, ...])` (only `somia:test` traces are deleted) |

## Instrumentation bugs

| Symptom | Fix |
| --- | --- |
| Duplicate runs for one request | Remove either callback or `log_trace` / `start_run` on that path — keep one |
| Lost `thread_id` / checkpoints | Merge callbacks into existing config; do not replace `config` |
| Runs missing for async graph | Confirm handler is in `config["callbacks"]` for `ainvoke`/`astream` |
| Concurrent runs corrupted | Do not share one mutable handler across overlapping invokes |
| `log_trace` with empty / broken trace | Call `trace.start()`, finish spans, `trace.finish(...)`, pass `trace.to_dict()` (not the object) |
| Run card missing input/output | Set top-level `log_trace(input=..., output=...)`; do not rely on spans alone |
| Status rejected / confusing UI | `log_trace` uses SUCCESS/FAILED; trace/spans use OK/ERROR |
| Node steps missing in UI | Call `span.set_node_id(...)`; `kind="node"` without `node_id` is dropped |
| Token counts missing | Top-level tokens use `prompt`/`completion`/`total`; span usage uses `*_tokens` |
| Non-JSON / Pydantic payloads fail | Dump to dict/str before `log_trace` / span finish |
| Child run not nested in Monitor | Call `link_child_pipeline_run` inside the parent span that made the call; do not use nested `start_run` as composition |
| `link_child_pipeline_run` seems ignored | No active `start_run` (fail-open no-op), or the handler path was used — composition needs `start_run` |
| `caller_*` missing on the child run | Pass them on the child's `start_run` / `log_trace` / `sessions.*`; unresolvable IDs are dropped server-side — do not invent them |

## Identifiers

| Symptom | Fix |
| --- | --- |
| 400 on server eval for external agent | Use local eval with `agent_fn` + slug |
| Confused slug vs pipeline id | External monitoring/eval local → string slug; hosted sessions/server eval → numeric pipeline id |

## Eval

| Symptom | Fix |
| --- | --- |
| `ValueError: profile_id is required` | Pass `profile_id` or set `SOMIA_PROFILE_ID` |
| `ValueError: dataset_id is required when agent_fn is provided` | Pass `dataset_id` or set `SOMIA_DATASET_ID` |
| A call meant as ad-hoc / local became a server eval | `SOMIA_DATASET_ID` was set and neither `agent_fn` nor `runs` was passed; pass the mode's arguments explicitly |
| `somia eval` exit `2` | Missing env (`SOMIA_API_KEY`, slug, dataset, profile) or `--agent` cannot be imported — run from the repo root, check `package.module:function` |
| `somia eval` exit `1` with "the judge scored none of the examples" | The profile's criteria could not score these outputs (reasons printed). Check the profile in Somia; this is not an agent regression |
| `somia eval` exit `1` "below" | Real quality gate failure; read the listed failed criteria, or `--json` / `client.evaluations.get_run(...)` for every judge reason |
| `ValueError: Provide agent_fn ... or set_ids` | Pass one complete mode: `agent_fn`, `runs=`, or `set_ids`/`dataset_id` |
| `ValueError: runs cannot be combined with agent_fn` | Ad-hoc `runs=` cannot be mixed with local `agent_fn` |
| `ValueError: mapping_input and input_fields apply only to local evals` | Mapping is local-only — drop it on ad-hoc / server eval |
| `mapping_coverage.resolvable == 0` | Nothing was submitted; fix `mapping_input` / `input_fields` (or dataset keys) |
| Unresolved required fields with `force=False` | Supply mapping, or pass `force=True` to skip those examples |
| `TimeoutError` on `wait` | Raise timeout, check run in UI, verify network |
| Async agent fails in local thread pool | Wrap with sync `agent_fn` |

## Version skew

If installed `somia` differs from this skill's `sdk-doc-version` (`0.1.0a6`):

1. Check `references/sdk-api.md` → "Feature availability" for what the
   installed version supports; propose an upgrade for missing features.
2. Prefer `inspect.signature` on the installed package.
3. Do not invent APIs from memory.
4. Tell the user about the mismatch.

## Verify

```bash
somia verify                                  # one test execution to the configured destination
somia verify --discard                        # same, then delete the test execution
python scripts/verify_integration.py --offline
python scripts/verify_integration.py --live   # needs real credentials; also reads logging status
```
