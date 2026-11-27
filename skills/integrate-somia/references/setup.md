# Somia setup

## Detect the environment

1. Confirm Python `>=3.11`.
2. Find the package manager (`uv`, `poetry`, `pip`, `pipenv`).
3. Check whether `somia` is already declared and which version is installed;
   compare with `references/sdk-api.md` → "Feature availability" for the
   features you are about to use.
4. Detect LangGraph / LangChain imports before choosing extras.
5. Detect the **runtime** (web service, serverless, task worker, script) — it
   decides inline vs background delivery (`references/monitoring.md` →
   "Delivery"). `scripts/detect_repository.py` reports hints.
6. Detect CI (`.github/workflows/`, `.gitlab-ci.yml`, …) if the user wants an
   eval gate.

## Install

Default (monitoring via `start_run` / `log_trace`, evals, sessions):

```bash
pip install somia --pre
```

Pin when the project requires reproducibility (pin the newest version that
has the features you use — see "Feature availability"):

```bash
pip install "somia==0.1.0a6"
```

If an existing pin is older than a feature you need (e.g. `background=True`
needs `0.1.0a6`), propose bumping the pin; do not reimplement the feature.

LangGraph callback integration only:

```bash
pip install "somia[langgraph]" --pre
```

Add the dependency to the project's dependency file (`pyproject.toml`,
`requirements.txt`, etc.) using the project's usual style. Do not invent a
second dependency management system.

## Client factory

Use `SomiaClient.from_env()` — do not copy a local factory. See
`assets/python-client-factory.py`.

```python
from somia import SomiaClient

with SomiaClient.from_env() as client:
    ...
```

Optional kwargs (`api_key=`, `base_url=`) override environment values.

For long-lived apps (e.g. shared callback handler), keep one client and close on
shutdown.

## Environment configuration

Copy placeholders from `assets/env.example` into the project's `.env.example`.
Never write real API keys into the repository.

Minimum for monitoring:

- `SOMIA_API_KEY`
- `SOMIA_AGENT_SLUG` (external agents)
- `SOMIA_WORKSPACE_ID` (integer; required by `log_trace` / `start_run` /
  `SomiaCallbackHandler`)

Optional:

- `SOMIA_BASE_URL` — API base URL (default `https://platform.somiasolutions.com/api`).
- `SOMIA_AGENT_VERSION` — version label attached to each run.
- `SOMIA_ENVIRONMENT` — environment label attached to each run (for example
  `production`, `staging`). Read by `start_run` and `somia verify`; pass
  `environment=` explicitly to `log_trace` / `SomiaCallbackHandler`.
- `SOMIA_MONITORING_ENABLED` — `start_run` only sends runs when truthy
  (default `true`).
- `SOMIA_TEST_RUN` — set to `true` **only while setting up or debugging**. Every
  run is tagged `somia:test` and kept out of production numbers (see
  `references/monitoring.md` → "Test mode"). Leave it unset or commented out in
  `.env.example` and in production.
- `SOMIA_BACKGROUND_SUBMIT` — `true` makes `start_run` send runs from a
  background thread (same as `background=True`). Prefer the explicit argument
  in code; use the env var when the same code runs in several runtimes.
- `SOMIA_DEBUG` — `true` adds stack traces to SDK warnings.

For evals and `somia eval`: `SOMIA_DATASET_ID`, `SOMIA_PROFILE_ID` (UUIDs from
the Somia UI). `client.eval` and `somia eval` read them automatically.

## Verify the connection

Only with real credentials available locally (never invent them). Two steps:

1. **Check the destination** with the SDK CLI. It sends one sample execution
   tagged `somia:test` and prints the API host, workspace id, agent slug,
   environment and version, then the result:

   ```bash
   somia verify
   # or override the env defaults:
   somia verify --agent-slug support-bot --workspace-id 42 --environment staging --agent-version 2.4.0
   ```

   Exit codes: `0` accepted, `1` rejected or unreachable (prints the error
   `code`, message and hint — see `references/troubleshooting.md` → "API
   errors"), `2` missing or invalid configuration.

   It also prints **"Somia received"** (input / output /
   metadata / trace stored, criteria skipped without a trace). "Trace: no" is
   expected here — `verify` sends no trace. Add `--discard` to delete the test
   execution afterwards.

2. **Run your own agent once in test mode**, so the real integration path is
   checked (input, output, metadata and trace as your code sends them):

   ```bash
   SOMIA_TEST_RUN=true python path/to/your_agent_entrypoint.py
   ```

   With background delivery, make sure that entrypoint flushes (or exits
   normally) so the run is actually sent.

3. **Confirm what arrived.** Ask the user to check **Somia → Monitor → Set up
   logging**, or check it from code:

   ```python
   from somia import SomiaClient

   with SomiaClient.from_env() as client:
       status = client.logging.status()          # SOMIA_AGENT_SLUG / SOMIA_WORKSPACE_ID
       if status.latest_test:
           print("trace spans:", status.latest_test.artifacts.trace.span_count)
       for rejection in status.rejections:
           print(rejection.code, rejection.message, rejection.hint)
   ```

   Rejected attempts are listed in both places with the fix. Test executions
   can be removed afterwards with `client.logging.discard_tests([...])`.

On SDKs older than `0.1.0a6` there is no `somia` command; propose upgrading.
If upgrading is not possible, fall back to a cheap authenticated call:

```python
from somia import SomiaClient

with SomiaClient.from_env() as client:
    next(client.workspaces.iter_all(per_page=1), None)
```

If credentials are missing, document the required env vars and stop — do not
fabricate keys or call production endpoints with placeholders.

## After setup

Continue with `references/monitoring.md`, `references/evaluations.md` or
`references/platform-data.md` depending on the user's goal.
