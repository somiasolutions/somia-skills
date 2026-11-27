# Somia evaluations

Use `client.eval(...)` to score an agent. Read `references/sdk-api.md` for the
exact signature.

Somia’s loop is: monitor → debug from traces → build/promote a validation set →
eval after changes. This file covers the **eval** step. For how monitoring I/O
should be shaped so it can become validation examples later, see
`references/monitoring.md` → "Eval-eligible I/O and debug-useful traces".

## Prerequisites (do not invent)

Local and server evals need IDs that already exist in Somia:

- `profile_id` — eval profile UUID (dashboard or `SOMIA_PROFILE_ID`)
- `dataset_id` / `set_ids` — validation set / dataset UUID(s) (dashboard or
  `SOMIA_DATASET_ID`)

`client.eval` reads `SOMIA_PROFILE_ID` and `SOMIA_DATASET_ID` itself when the
arguments are omitted (`0.1.0a6`+); explicit arguments win and `set_ids` wins
over either dataset source. Do not add `os.environ[...]` plumbing for them.

Ad-hoc eval (`runs=`) still needs `profile_id`; `dataset_id` is optional.

**Default:** take IDs from the user or env. Do **not** create validation sets,
criteria, or eval profiles as part of a normal integration unless the user
explicitly asks to manage those resources via the API.

## Contract with monitoring

Local eval’s `agent_fn(input_data)` should accept the **same semantic shape** as
monitored run `input`. Scorable agent results should match monitored run
`output`.

| If … | Then … |
| --- | --- |
| Monitoring was integrated first | Reuse that input/output contract for `agent_fn` and dataset examples |
| Eval is requested first | Prefer the dataset’s `input_data` shape; if also adding monitoring, log that same contract |
| Shapes disagree | Ask which boundary is canonical, **or** keep `agent_fn` as-is and pass `mapping_input` / `input_fields` |

Traces are for **debugging and improving** the agent between evals — not a
substitute for dataset `expected_output`. Dataset `input_data` /
`expected_output` may be strings or structured JSON (dicts).

## Three modes

| Mode | When | Key args |
| --- | --- | --- |
| Local | External agent runs in this process | `agent_fn=...`, `agent_id="slug"`, dataset (arg or env); optional mapping |
| Ad-hoc | Already-produced `{input, output}` rows | `runs=[...]`, no `agent_fn`; `dataset_id` optional |
| Server | Agent is a hosted Somia pipeline | no `agent_fn` / no `runs`, `agent_id=123`, `set_ids=[...]` |
| CI gate | Block a PR when the agent gets worse | `somia eval --agent module:function --fail-under N` (see "Evaluate in CI") |

Ambiguous / incomplete args raise `ValueError`. Requesting server eval for an
external-only agent returns HTTP 400 — switch to local mode with `agent_fn`.
Careful: with `SOMIA_DATASET_ID` set, a `client.eval(agent_id=...)` call with
neither `agent_fn` nor `runs` becomes a **server** eval of that set.

Do **not** combine `runs` with `agent_fn` or `set_ids`. Mapping args
(`mapping_input`, `input_fields`) and `max_workers` are local-only.

## Local eval (typical for client agents)

1. Reuse the project's public invoke function; do not rewrite the agent solely
   for evals.
2. `agent_fn(input_data) -> JSON-serializable output` must be **sync**.
3. If the agent is async, wrap it (e.g. `asyncio.run` / shared loop) inside
   `agent_fn`.
4. Handle exceptions inside `agent_fn` when you want structured error outputs;
   uncaught exceptions are recorded as failed examples by the local thread pool.
5. Pass external slug as `agent_id="my-agent"` (forwarded as `agent_slug`).
6. Set `agent_version` to distinguish candidates (branch, commit, prompt rev).
7. Call `eval_result.wait(timeout=...)`.
8. Optionally pass `max_workers` to cap local `agent_fn` concurrency (default 4).
   It is not a platform setting — omit unless tuning local load / rate limits.
9. If dataset keys differ from `agent_fn` fields, pass `mapping_input` /
   `input_fields` (below). Do not silently reshape `agent_fn`.

```python
def agent_fn(input_data):
    return invoke_agent(input_data)  # existing project entrypoint

eval_result = client.eval(
    agent_fn=agent_fn,
    agent_id=os.environ["SOMIA_AGENT_SLUG"],
    agent_version=os.getenv("SOMIA_AGENT_VERSION", "local"),
    # dataset_id / profile_id default to SOMIA_DATASET_ID / SOMIA_PROFILE_ID
)
eval_result.wait(timeout=600)
```

Template: `assets/python-eval-example.py`.

## SDK-side input mapping (local only)

`mapping_input` remaps each dataset example onto the fields `agent_fn` expects.
This is **SDK-side only** — platform saved mappings are not applied on
`/v1/external/eval/submit`.

Pass-through: if neither `input_fields` nor `mapping_input` is given, each
example’s `input_data` is handed to `agent_fn` unchanged.

```python
eval_result = client.eval(
    agent_fn=agent_fn,
    agent_id=os.environ["SOMIA_AGENT_SLUG"],
    input_fields=[
        {"name": "question", "type": "string", "required": True},
        {"name": "locale", "type": "string", "required": False},
    ],
    mapping_input={
        "question": "q",                   # shorthand: pull from set field "q"
        "locale": {"constant": "en-US"},   # fixed value, not from the set
    },
    force=True,  # default: skip unresolved required fields
)
print(eval_result.mapping_coverage)
# {"total": N, "resolvable": M, "unresolved_fields": [...]}
```

Mapping entries:

| Shape | Meaning |
| --- | --- |
| `"question": "q"` | Pull agent field `question` from dataset field `q` |
| `"locale": {"constant": "en-US"}` | Constant, not from the set |
| `"question": {"set_field": "q"}` | Explicit set-field form of the shorthand |

When `input_fields` is set and a field is omitted from `mapping_input`, the SDK
auto-matches by name against the example’s keys.

Resolution rules:

- Unresolved **required** fields skip that example when `force=True` (default).
- Unresolved **optional** fields are omitted from the payload (never a failure).
- `force=False` raises `ValueError` if any required field is unresolved.
- If `mapping_coverage.resolvable == 0`, nothing is POSTed (the API rejects an
  empty `runs` list) and `wait()` returns immediately with `status="finished"`.
  Always print `mapping_coverage`.

Ask (or propose one default and confirm) before inventing a mapping when dataset
keys vs `agent_fn` keys are unclear — same style as monitoring I/O.

Optionally persist the same fields on an **external** pipeline version when the
user asks:

```python
client.pipelines.versions.create(
    pipeline_id,
    version="v1.1.3",
    input_fields=[
        {"name": "question", "type": "string", "required": True},
        {"name": "locale", "type": "string", "required": False},
    ],
)
```

Do not set `input_fields` on internal pipelines (derived from the Begin node;
the platform rejects it).

## Ad-hoc eval (already-produced runs)

Use when the user already has `{input, output}` rows (a batch, a notebook, a
CI artifact) and does not want the SDK to call `agent_fn`.

```python
eval_result = client.eval(
    agent_id=os.environ["SOMIA_AGENT_SLUG"],
    runs=[
        {"input": {"question": "hello"}, "output": {"answer": "hi"}},
        {"input": {"question": "bye"}, "output": {"answer": "goodbye"}},
    ],
    # dataset_id=...  # optional
)
eval_result.wait(timeout=600)
```

`runs` must be a non-empty list. Each row is submitted as-is to
`POST /v1/external/eval/submit`. Mapping is not applied. If `SOMIA_DATASET_ID`
is set, that dataset id is sent with the rows too.

## Server eval (hosted pipelines only)

```python
eval_result = client.eval(
    agent_id=123,                # numeric pipeline id
    set_ids=["set-uuid"],        # or rely on SOMIA_DATASET_ID
)
eval_result.wait(timeout=600)
```

## Evaluate in CI (`somia eval`, `0.1.0a6`+)

When the user wants evals in CI / to block pull requests, prefer the CLI over a
hand-written script:

```bash
somia eval --agent my_project.agent:run --fail-under 7 --agent-version "$GITHUB_SHA" --json somia-eval.json
```

1. `--agent` is `package.module:function`, imported from the repo root and
   called with each example's input — exactly the `agent_fn` contract (sync,
   JSON-serializable output). Point it at the existing public entrypoint, or at
   a small adapter module (e.g. `evals/somia_agent.py`) when the agent is async,
   needs setup, or the dataset fields differ (the CLI has no mapping flags).
2. Dataset, profile, slug and version come from `--dataset` / `--profile` /
   `--agent-slug` / `--agent-version` or `SOMIA_DATASET_ID` /
   `SOMIA_PROFILE_ID` / `SOMIA_AGENT_SLUG` / `SOMIA_AGENT_VERSION`.
3. `--fail-under` is the user's quality bar on the Validate overall score.
   **Ask** for it; do not invent a business threshold. Without it the job
   still fails on a failed / refused run or when the judge scored
   none of the examples.
4. Use the commit SHA (or PR number) as `--agent-version` so each candidate
   appears side by side in Validate.
5. Exit codes: `0` passed, `1` below threshold / run failed / refused / nothing
   scored, `2` missing configuration or the agent could not be imported.
6. Store `SOMIA_API_KEY` as a CI **secret**; dataset / profile ids can be CI
   variables. Never commit them.

GitHub Actions template: `assets/github-actions-somia-eval.yml`. For other CI
systems, keep the same three steps: install `somia --pre` (pinned), set the
env vars from secrets, run `somia eval ...`.

`somia eval` runs the agent in the CI job itself, so the agent's own
dependencies and credentials (LLM keys, etc.) must be available there too.
Mention that in the final report.

## Read results back (`client.evaluations`)

To compare candidates, explain a failed CI gate, or feed judge reasons to the
assistant:

```python
runs = client.evaluations.list_runs(agent_slug="support-bot", workspace_id=42)
run = client.evaluations.get_run(runs.items[0].eval_run_id)
for result in run.results or []:
    print(result.example_id, result.auto_score, result.criterion_results)
```

See `references/platform-data.md` for the full analysis loop.

## Relationship to monitoring

- Running an eval does **not** require changing observability wiring.
- Do not add `log_trace` / callback instrumentation solely because the user asked
  for an eval, unless they also asked for monitoring.
- Local eval submits run outputs for scoring; it is not a substitute for
  production `log_trace` monitoring.
- When both exist, keep **one shared input/output contract** so production runs
  remain promotable into the validation set you eval against. Use mapping when
  the dataset shape differs from that contract — do not fork `agent_fn`.

## CI notes

- Prefer `somia eval` (above). Write a custom `client.eval` script only when
  the user needs `mapping_input`, ad-hoc `runs=`, or custom reporting.
- Store `SOMIA_API_KEY` as a CI secret; dataset and profile ids as variables.
- Prefer a pinned `somia` version.
- Lower `--max-workers` / `max_workers` if the agent hits upstream rate limits
  (client-side concurrency only — unrelated to platform workers).
- In a custom script, fail the job on `eval_result.status == "failed"`, on zero
  scored examples, or on a minimum score threshold the user defines — do not
  invent business thresholds.
- Inspect `mapping_coverage` in CI logs when mapping is used; treat
  `resolvable == 0` as a mapping failure, not a successful empty eval.
