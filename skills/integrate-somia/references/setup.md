# Somia setup

## Detect the environment

1. Confirm Python `>=3.11`.
2. Find the package manager (`uv`, `poetry`, `pip`, `pipenv`).
3. Check whether `somia` is already declared and which version is installed.
4. Detect LangGraph / LangChain imports before choosing extras.

## Install

Default (monitoring via `start_run` / `log_trace`, evals, sessions):

```bash
pip install somia --pre
```

Pin when the project requires reproducibility:

```bash
pip install "somia==0.1.0a4"
```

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

For evals: `SOMIA_DATASET_ID`, `SOMIA_PROFILE_ID` (UUIDs from the Somia UI).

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

2. **Run your own agent once in test mode**, so the real integration path is
   checked (input, output, metadata and trace as your code sends them):

   ```bash
   SOMIA_TEST_RUN=true python path/to/your_agent_entrypoint.py
   ```

   Then ask the user to confirm in **Somia → Monitor → Set up logging** that
   the test execution arrived with the expected artifacts. Rejected attempts
   are listed there too.

`somia verify` ships with SDK versions newer than `0.1.0a4`. If the installed
version has no `somia` command, fall back to a cheap authenticated call:

```python
from somia import SomiaClient

with SomiaClient.from_env() as client:
    next(client.workspaces.iter_all(per_page=1), None)
```

If credentials are missing, document the required env vars and stop — do not
fabricate keys or call production endpoints with placeholders.

## After setup

Continue with `references/monitoring.md` or `references/evaluations.md`
depending on the user's goal.
