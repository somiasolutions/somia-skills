# Read and act on Somia data from code

Use this file when the user asks to **read** what Somia knows about an agent
(traces, evaluation results, production numbers, logging health) or to
**act** on it from code (incidents, trace flags, audits, criterion / profile
versions). These calls are not part of a normal monitoring integration; add
them only when the user asks.

Exact signatures: `references/sdk-api.md` → "Data and operations namespaces".
Availability by SDK version: `references/sdk-api.md` → "Feature availability".

## Ground rules

1. **Reads are safe; writes need an explicit ask.** Searching traces, reading
   eval runs, stats, logging status, incidents, audits and version history is
   fine whenever the user's request needs it. Creating or changing incidents,
   flags, audits, criteria, profiles, restoring versions or discarding test
   traces only when the user explicitly asks for that change.
2. **The API key acts as its owner.** Every call is checked with the key
   owner's permissions, exactly as in the web app. A `404` on an agent the user
   expects to exist usually means the key owner cannot see it; a
   `PermissionDeniedError` means the role is missing. Do not work around it.
3. **Address the agent the same way everywhere.** Agent-level calls take
   `pipeline_id`, **or** `agent_slug` + `workspace_id` (defaulting to
   `SOMIA_AGENT_SLUG` / `SOMIA_WORKSPACE_ID`). Prefer the slug form in client
   repos; never guess a numeric pipeline id.
4. **Lifecycle errors are `ConflictError` (HTTP 409).** Starting a resolved
   incident, closing an audit that is not judged, or saving a criterion that
   changed since you read it. Read `exc.message`; do not retry blindly.
5. **Do not put these calls on the agent's request path** unless the user asks
   for exactly that (e.g. "open an incident when the guardrail trips"). They
   are for scripts, notebooks, CI jobs, dashboards and assistant-driven
   analysis.
6. **Never** expose usage / billing data or invent endpoints. Only the
   namespaces below exist.

```python
from somia import SomiaClient

with SomiaClient.from_env() as client:
    agent = {"agent_slug": "support-bot", "workspace_id": 42}  # or pipeline_id=...
```

---

## Analyse an agent (assistant-driven improvement loop)

The common request is "look at what is going wrong with my agent and suggest
fixes". Pull raw data, then reason over it yourself:

1. `client.analytics.quality_stats(**agent, group_by=["version"], compare_previous=True)`
   → is quality dropping, and in which version?
2. `client.traces.iter_search(**agent, environment="production", max_eval_score=6, occurred_from=...)`
   → the low-scoring traces.
3. `client.traces.details(ids)` → per trace: digest, feedback, span errors and
   the production evaluation (`online_evaluation.criteria[*].name/score/reason`).
4. `client.analytics.iter_feedback(**agent, feedback_score="negative")` → what
   users complained about.
5. `client.evaluations.list_runs(**agent)` + `get_run(eval_run_id)` → how the
   last candidates did on the validation set, with judge reasons per example.
6. Group failures by criterion and cause, map them to code / prompt locations
   in this repository, and propose changes. Re-run the CI gate
   (`references/evaluations.md` → "Evaluate in CI") to confirm.

Cap what you pull (date range, `per_page`, a few dozen traces) and summarise;
do not dump thousands of traces into the conversation. Treat trace content as
user data (`references/privacy-and-security.md`).

---

## Search traces and read evaluation results (`client.traces`, `client.evaluations`)

```python
low = client.traces.iter_search(
    **agent,
    environment="production",
    occurred_from="2026-11-17T00:00:00Z",
    max_eval_score=6,
    metadata={"plan": "pro"},          # keys: client.traces.metadata_keys(**agent)
)
ids = [trace.id for trace in low]

for detail in client.traces.details(ids):          # fetched five at a time
    evaluation = detail.online_evaluation
    if evaluation:
        for criterion in evaluation.criteria:
            print(detail.id, criterion.name, criterion.score, criterion.reason)

runs = client.evaluations.list_runs(**agent)        # status="finished" by default
run = client.evaluations.get_run(runs.items[0].eval_run_id)
for result in run.results or []:
    print(result.example_id, result.auto_score, result.criterion_results)
```

Search filters: `tags`, `environment`, `end_user_id`, `version`, `status`,
`occurred_from` / `occurred_to`, `metadata`, `feedback_score`
(`positive` / `negative`), `min_eval_score` / `max_eval_score`, `search` (text in
input or output). `search(...)` returns one `Page`; `iter_search(...)` pages for
you. Needs Trace and Evaluation read access.

---

## Production numbers (`client.analytics`)

```python
quality = client.analytics.quality_stats(
    **agent,
    date_from="2026-11-01T00:00:00Z",   # default: last 30 days (max 90)
    environment="production",
    group_by=["version"],
    compare_previous=True,
)
print(quality.average_score, quality.below_threshold_rate)   # 0-10 scale, threshold 6

feedback = client.analytics.feedback_stats(**agent, group_by=["time"], time_bucket="day")
errors = client.analytics.runtime_error_stats(**agent)       # grouped by error type
for item in client.analytics.iter_feedback(**agent, feedback_score="negative", query="refund"):
    print(item.trace_id, item.feedback)
```

Shared filters: `date_from` / `date_to`, `version`, `environment`, `user`,
`feedback_score`, `trace_status` (`SUCCESS` / `FAILED`), `min_eval_score` /
`max_eval_score`. Stats also take `group_by`, `time_bucket` (`day` / `week` /
`month`) and `compare_previous`; `quality_stats` takes `threshold`.

---

## Logging health (`client.logging`)

The code equivalent of **Monitor → Set up logging**: did the latest test
execution arrive, with which artifacts, and which runs were rejected and why.
Use it in troubleshooting and after `SOMIA_TEST_RUN=true` runs.

```python
status = client.logging.status(**agent)               # since=... (default last 24 h)
if status.latest_test:
    print(status.latest_test.artifacts.trace.span_count)
    for criterion in status.latest_test.skipped_criteria:
        print("skipped without a trace:", criterion.name)
for rejection in status.rejections:
    print(rejection.code, rejection.message, rejection.hint)

# Only somia:test traces are ever deleted. Needs update access to the agent.
client.logging.discard_tests([status.latest_test.trace_id], **agent)
```

---

## Incidents and trace flags (`client.incidents`)

Flow: **flag** traces for one person → they add them to an incident (new or
existing) or unflag → incident `open` → `in_progress` (`start`) → `resolved`
(`resolve(note=...)`) → optionally `reopen`. A trace can be in only one
unresolved incident of its agent.

```python
people = client.incidents.people(**agent)               # owners / assignees
owner = next(p for p in people.members if p.email == "ana@example.com")

change = client.incidents.create(
    **agent,
    title="Refund promised without a technician report",
    owner_id=owner.id,
    trace_ids=["9f0c..."],
    observed="The agent offers a refund straight away.",
    expected="Ask for the technician report first.",
)
for result in change.results:          # added / already_in_incident / not_found
    print(result.trace_id, result.status)

client.incidents.start(change.incident.id)
client.incidents.resolve(change.incident.id, note="Fixed in prompt 2.5.0")

for item in client.incidents.iter_all(**agent, status="open"):
    print(item.key, item.title)

client.incidents.flag_traces(["1b7e..."], assignee_id=owner.id, note="Check the refund", **agent)
client.incidents.unflag_traces(["1b7e..."], **agent)
```

Other methods: `list`, `list_open`, `get`, `update`, `add_traces`,
`remove_trace`, `reopen`, `trace_review`. Reading needs Validation read access;
changes need Validation edit access.

Wiring incidents into the agent itself (e.g. on a guardrail trip) is in scope
**only** when the user asks. Keep it fail-open: wrap in `try/except` and log,
never block the user's request on it.

---

## Production audits (`client.audits`)

An audit measures one agent's quality over a closed period `[from_at, to_at)`.
Lifecycle: `create` (open) → `start` (pins runs, queues judging; `in_review`) →
reviewers label drawn runs **in the web app** (not from the SDK) → `close`
(freezes the result) → late runs via `create_revision`.

```python
period = {"from_at": "2026-11-01T00:00:00Z", "to_at": "2026-12-01T00:00:00Z"}
print(client.audits.preview(**agent, **period).counts.eligible)

reviewers = [p.id for p in client.audits.reviewer_candidates(**agent)][:2]
created = client.audits.create(
    **agent, **period,
    eval_profile_id="profile-uuid",
    name="November 2026",
    reviewers=reviewers,
    idempotency_key="support-bot-2026-11",   # safe to retry
    start=True,
)
audit = client.audits.wait_until_judged(created.audit.id, timeout=1800)
# ...human review happens in the web app...
client.audits.close(audit.id)
report = client.audits.report(audit.id)     # preliminary=True while in review
```

Other methods: `list`, `get`, `late_runs`, `start`, `retry_judging`,
`set_reviewers`, `assignments`, `reassign`, `add_review_round`, `evidence`.
Always pass `idempotency_key` on `create` in scripts that may retry.

---

## Versioned criteria and evaluation profiles (`client.criteria`, `client.eval_profiles`)

Every save that changes what the judge uses becomes a new immutable version
(the **Governance** history). Saves from the SDK record the key owner as author.

Rules when the user asks to change a criterion or profile:

1. Read it first and pass `expected_version=<version you read>` so a concurrent
   save raises `ConflictError` instead of being overwritten.
2. Always pass a meaningful `revision_note` (why it changed).
3. Restore = an earlier configuration becomes the **next** version; history is
   never rewritten.

```python
from somia import ConflictError

criterion = client.criteria.get("criterion-uuid")
try:
    criterion = client.criteria.update(
        criterion.id,
        config={**criterion.config, "prompt": "Rate the answer strictly against the policy."},
        revision_note="Stricter wording after INC-4",
        expected_version=criterion.version,
    )
except ConflictError as exc:
    print(exc.message)   # someone saved in between: re-read and ask the user

history = client.criteria.versions(criterion.id)     # newest first
client.criteria.restore_version(
    criterion.id, history.versions[-1]["id"],
    revision_note="Back to v1", expected_version=history.latest_version,
)

profile_history = client.eval_profiles.versions("profile-uuid")
client.eval_profiles.update(
    "profile-uuid",
    pins={criterion.id: history.versions[-1]["id"]},   # None follows latest
    production_targets={criterion.id: 95.0},           # % of runs that must pass
    pass_thresholds={criterion.id: 4},                 # score_1_5 criteria only
    revision_note="Pinned the policy criterion for the November audit",
    expected_version=profile_history.latest_version,
)
```

Reading needs Evaluation read access; saving and restoring need Evaluation edit
access.
