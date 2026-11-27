---
name: integrate-somia
description: >-
  Integrates the Somia Python SDK (`somia`) into agent repositories and uses it
  from code. Use when installing or configuring Somia, logging runs with
  start_run / SomiaClient.log_trace / SomiaTrace, adding SomiaCallbackHandler
  to LangGraph, sending runs in the background (background=True,
  SOMIA_BACKGROUND_SUBMIT, somia.flush, handler.flush) in services, serverless
  functions or task workers, linking child pipeline runs
  (link_child_pipeline_run, caller_run_id), attaching feedback on traces,
  uploading historical runs (backfill), running client.eval (mapping_input,
  input_fields, ad-hoc runs=), gating CI / pull requests on evaluation scores
  (somia eval --fail-under), verifying production logging (test mode, somia
  verify, client.logging rejections), reading an agent's traces, evaluation
  results, feedback and quality stats to debug or improve it (client.traces,
  client.evaluations, client.analytics), managing incidents and trace flags,
  production audits, or criterion / evaluation-profile versions from code, or
  troubleshooting Somia monitoring and API error codes. Triggers on Somia,
  SOMIA_API_KEY, SOMIA_AGENT_SLUG, SOMIA_TEST_RUN, SOMIA_BACKGROUND_SUBMIT,
  SomiaClient, SomiaCallbackHandler, SomiaTrace, start_run, node_span,
  llm_span, tool_span, somia.flush, link_child_pipeline_run, mapping_input,
  somia verify, somia eval, fail-under, client.logging, client.incidents,
  client.audits, client.analytics, client.evaluations, ConflictError,
  integrate-somia. Do not use for generic LangGraph explanations unrelated to
  Somia.
metadata:
  author: somia
  version: "0.2.0"
  sdk-doc-version: "0.1.0a6"
---

# Integrate Somia

When invoked (including via `/integrate-somia`), inspect **this** repository and
integrate Somia with the smallest safe change. Preserve the existing
architecture and avoid unrelated changes. Do not create validation sets,
criteria, or eval profiles unless asked.

This skill is for **clients installing `somia` from PyPI** — never assume the
SDK source repository is available.

## Why Somia (product loop)

Somia is for **validating and improving AI agents**:

```text
Monitor runs (input / output / trace)
  → Debug failures and understand behavior from the trace
  → Promote production I/O into a validation set
  → Change the agent
  → Eval against that set
  → Ship when quality is good enough
```

When instrumenting, choose **eval-eligible** run `input`/`output` (payloads you
could later turn into validation examples and feed to `agent_fn`) and
**debug-useful** traces (what the agent did and how). See
`references/monitoring.md` → "Eval-eligible I/O and debug-useful traces".

Do **not** create validation sets during a normal integrate unless the user
asks — but **shape** monitoring so that path stays open.

The same loop also runs **from code**: a CI gate (`somia eval --fail-under`)
blocks changes that make the agent worse, and the read APIs (traces with judge
reasons, eval results, feedback, quality stats) let you diagnose an agent and
propose fixes in this repository (`references/platform-data.md`).

## Non-goals

- Do not create validation sets, criteria, eval profiles, knowledge bases, or
  pipelines unless the user explicitly asks to manage those resources via the API.
- Do not create or change incidents, trace flags, audits, criterion / profile
  versions, or discard test traces unless the user explicitly asks for that
  change. Reading Somia data to answer the user's question is fine.
- Prefer dataset/profile IDs from the Somia dashboard (or existing env vars).
- Do not turn this into a general Somia platform API tutorial.
- Feedback on traces, historical run/trace upload, child-pipeline linking, eval
  mapping / ad-hoc `runs=`, the CI gate, and reading or acting on Somia data
  **are in scope** when the user asks — use `references/feedback.md`,
  `references/historical-upload.md`, `references/monitoring.md` (composing
  agents), `references/evaluations.md`, and `references/platform-data.md`.
- Declaring `input_fields` on a pipeline version is only in scope when the user
  wants that contract persisted via the API.

## Core rules

1. Inspect the repository before modifying files.
2. Never invent Somia SDK imports, methods, or parameters.
3. Read `references/sdk-api.md` before writing SDK code. Prefer signatures from
   the installed package (`inspect`) when they differ from this skill.
4. Pick exactly one primary integration path (see decision table).
5. One user-visible agent execution → one Somia root run. Do not dual-instrument
   the same path with both `SomiaCallbackHandler` and `log_trace` / `start_run`.
6. For manual monitoring prefer `start_run` + `node_span` / `llm_span` /
   `tool_span`. If using raw `log_trace`: pass `trace.to_dict()` (never the
   object); set top-level `input`/`output`; use `SUCCESS`/`FAILED` on the run
   and `OK`/`ERROR` on the trace. Read the run construction contract in
   `references/monitoring.md`.
   `log_run` remains a deprecated alias and should only be used for backward
   compatibility.
7. Calling another Somia agent or hosted pipeline is a **child run**, not a
   nested `start_run` in the same process. Link it with
   `link_child_pipeline_run` on the parent span; pass `caller_*` on the child.
   Nested `start_run` shares the outer run and must not be used as composition.
   See `references/monitoring.md` → "Composing agents".
8. Choose **eval-eligible** run input/output and **debug-useful** traces. Prefer
   payloads you could later add to a validation set and replay via `agent_fn`.
   If that mapping is non-obvious, **ask** (or propose a default and confirm).
   Do not dump full application state by default. See `references/monitoring.md`
   → "Eval-eligible I/O and debug-useful traces".
9. Preserve existing callbacks, config (`thread_id`, checkpointing, tags), and
   sync / async / streaming behavior.
10. Never hardcode credentials. Update `.env.example` only with placeholders.
11. Keep monitoring fail-open: agent execution must continue if Somia is down or
    misconfigured (when the chosen API supports it).
12. Make the integration idempotent: re-running this skill must not duplicate wiring.
13. Choose **delivery from the runtime** before coding: services use
    `start_run(..., background=True)`; serverless functions and task workers
    use background **and** `somia.flush()` before returning; the LangGraph
    handler always needs `handler.flush()` before its client closes or the
    process freezes. See `references/monitoring.md` → "Delivery".
14. Check the installed SDK version against `references/sdk-api.md` →
    "Feature availability" before using a feature; propose an upgrade rather
    than reimplementing a missing one.
15. API keys act with their owner's permissions. Treat `404` / `403` on Somia
    data as an access problem to report, not something to work around.

## Identifiers (critical)

| Identifier | Type | Use for |
| --- | --- | --- |
| `agent_slug` | string, e.g. `"support-bot"` | External agents: `log_trace`, `SomiaCallbackHandler`, local eval |
| `agent_id` (numeric) | int, e.g. `123` | Internal hosted pipelines: `sessions.*`, server-side eval |
| `agent_slug` + `workspace_id`, or `pipeline_id` | as above | Data / operations namespaces (`client.logging`, `traces.search`, `evaluations`, `analytics`, `incidents`, `audits`) — prefer slug + workspace |

Local eval takes `agent_id="my-slug"` and the SDK forwards it as `agent_slug` on
the wire. Do not mix slug and numeric pipeline id conventions.

## Repository inspection

Identify language, package manager, existing `somia` version, agent framework,
top-level execution boundary, sync/async/streaming, existing callbacks/tracing,
env conventions, and tests.

Optionally run:

```bash
python scripts/detect_repository.py
```

(from this skill directory, or copy the script into the target repo temporarily).

For Python, inspect when present: `pyproject.toml`, lockfiles, `requirements*.txt`,
agent entry points, and framework imports (`langgraph`, `langchain`). Also
identify the **runtime** (web service, serverless, task worker, script) and the
**CI system** — `detect_repository.py` reports `runtime_hints`,
`recommended_delivery` and `ci`.

## Decision table

| Situation | Preferred path | Read |
| --- | --- | --- |
| Somia not installed / not configured | Setup | `references/setup.md`, `references/privacy-and-security.md` |
| LangGraph (or LangChain callback-compatible) agent | `SomiaCallbackHandler` | `references/monitoring.md`, `references/sdk-api.md` |
| Custom / non-LangGraph agent | `start_run` + typed spans | `references/monitoring.md` (run construction contract), `references/sdk-api.md` |
| Agent runs in a web service, serverless function or task worker | Same path + the runtime's delivery mode (`background=True`, `somia.flush()`, `handler.flush()`) | `references/monitoring.md` → "Delivery" |
| User wants feedback on a trace (thumbs, rating, ground truth) | `client.traces.feedback` after `log_trace` | `references/feedback.md`, `references/sdk-api.md` |
| User wants to upload past / historical runs or traces | `log_traces` / `import_traces_from_file` first; per-row `log_trace` only when needed | `references/historical-upload.md`, `references/feedback.md` |
| User asks to validate / eval / dataset experiment | `client.eval` | `references/evaluations.md`, `references/sdk-api.md` |
| Dataset field names ≠ `agent_fn` fields | Local eval + `mapping_input` / `input_fields` | `references/evaluations.md` |
| Already-produced `{input, output}` rows to score | `client.eval(runs=...)` (ad-hoc) | `references/evaluations.md` |
| User wants evals in CI / to block PRs that make the agent worse | `somia eval --agent module:function --fail-under N` | `references/evaluations.md` → "Evaluate in CI", `assets/github-actions-somia-eval.yml` |
| This agent calls another Somia agent / hosted pipeline | `link_child_pipeline_run` + `caller_*` | `references/monitoring.md` (composing agents) |
| "Is logging working?" / runs rejected / setup wizard waiting | `somia verify`, `client.logging.status()` | `references/setup.md`, `references/troubleshooting.md` |
| "What is going wrong with my agent?" / improve it from production data | Read traces + judge reasons, feedback, quality stats, eval runs; propose code / prompt changes | `references/platform-data.md` → "Analyse an agent" |
| User asks to open / resolve incidents, flag traces, run an audit, or version / restore a criterion or profile | `client.incidents`, `client.audits`, `client.criteria`, `client.eval_profiles` | `references/platform-data.md` |
| User asks to call a hosted Somia pipeline | `client.sessions.*` | `references/sdk-api.md` (hosted sessions) |
| Somia already integrated | Verify or repair — do not duplicate | `references/troubleshooting.md` |

## Implementation workflow

1. Inspect the repository (or run `detect_repository.py`).
2. Select exactly one primary path from the table.
3. Read the required references (and `references/sdk-api.md` before any SDK code).
4. Check installed SDK version vs `metadata.sdk-doc-version` in this frontmatter.
5. Install or update dependencies only when necessary (`pip install somia --pre`;
   add `[langgraph]` only for callback integration).
6. Decide the delivery mode from the runtime (rule 13); ask if the runtime is
   unclear.
7. Apply the smallest coherent code change. Prefer a small module such as
   `integrations/somia/`. If eval-eligible I/O or trace depth is non-obvious,
   ask or confirm before coding.
8. Add env placeholders to `.env.example` — never real secrets.
9. Add or update tests when the project already has them.
10. Run formatter / type checker / tests when available.
11. Run `scripts/verify_integration.py --offline` when practical; with real
    credentials, also `somia verify`, one `SOMIA_TEST_RUN=true` execution and
    `client.logging.status()` (or `--live`) to confirm it arrived.
12. Review the diff for duplicated instrumentation, over-broad logged state,
    missing flushes, and exposed data.

## Verification checklist

- SDK import resolves for the chosen APIs.
- Existing callbacks/config were merged, not replaced.
- Async stays async; streaming stays streaming.
- Success and failure paths both close / submit the run (or handler does).
- Run input/output are eval-eligible (replayable / scorable); traces are useful
  for debugging multi-step behavior when applicable.
- Missing credentials produce documented fail-open or clear errors — no invented keys.
- No secrets committed.
- Re-running this skill would not add a second handler or second `log_trace` on the same path.
- Child Somia calls (when applicable) use `link_child_pipeline_run` on the parent
  span; nested `start_run` was not used as a second root.
- Runs always send `input`, and `output` unless the run is `FAILED` (Somia
  rejects them otherwise).
- Delivery matches the runtime: no inline submits blocking a user-facing
  service; every serverless handler / task that sends in the background
  flushes (in `finally`); the LangGraph handler is flushed before its client
  closes.
- CI gate (when added): `SOMIA_API_KEY` comes from CI secrets, `--agent` is
  importable from the repo root, and `--fail-under` is the user's threshold.
- No writes to Somia data (incidents, audits, versions, discards) the user did
  not ask for.
- When real credentials are available: `somia verify` succeeds, then the agent
  runs once with `SOMIA_TEST_RUN=true` and the user confirms the test execution
  in Somia → Monitor → Set up logging (`references/setup.md` → "Verify the
  connection"). `SOMIA_TEST_RUN` is not enabled in production config.

## Final report

Report: integration method selected, **eval-eligible input/output mapping and
trace depth**, **delivery mode and where the flush lives**, composition /
eval-mapping / ad-hoc / feedback / historical-upload / CI-gate choices when
applicable, files modified, dependency/version (and any feature that needs a
newer SDK), required env vars and CI secrets, verification commands run,
checks skipped, any Somia data read or changed, and any privacy or duplication
risks.

## Assets and scripts

- Copy-paste templates: `assets/` — `python-log-run-example.py` (inline,
  background and serverless), `python-langgraph-example.py`,
  `python-eval-example.py`, `github-actions-somia-eval.yml`,
  `python-analyze-agent-example.py`, `python-historical-upload-example.py`,
  `python-pipeline-link-example.py`
- Detection: `scripts/detect_repository.py` (frameworks, runtime, delivery, CI)
- Verification: `scripts/verify_integration.py --offline` (default) or `--live`
  (also reads logging status and recent rejections)
