"""Read-only analysis of an agent's production quality (somia >= 0.1.0a6).

Pulls the numbers, the low-scoring traces with the judge's reasons, negative
feedback and the latest evaluation run, so an AI coding assistant (or a person)
can group failures and propose fixes. Makes no changes in Somia.

Agent addressing: agent_slug + workspace_id (defaults: SOMIA_AGENT_SLUG /
SOMIA_WORKSPACE_ID), or pipeline_id=... instead. The API key acts with its
owner's permissions (Trace, Evaluation and Feedback read access).

See references/platform-data.md.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone

from somia import SomiaClient

MAX_TRACES = 30  # keep the pull small; summarise, do not dump


def analyze(days: int = 7, max_score: float = 6) -> None:
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()

    with SomiaClient.from_env() as client:
        agent: dict = {}  # e.g. {"agent_slug": "support-bot", "workspace_id": 42}

        quality = client.analytics.quality_stats(
            **agent, date_from=since, group_by=["version"], compare_previous=True
        )
        print("average score:", quality.average_score, "below threshold:", quality.below_threshold_rate)
        for group in quality.groups:
            print("  version", group.key.get("version"), group.average_score)

        ids = []
        for trace in client.traces.iter_search(
            **agent, environment="production", occurred_from=since, max_eval_score=max_score
        ):
            ids.append(trace.id)
            if len(ids) >= MAX_TRACES:
                break

        failing = Counter()
        for detail in client.traces.details(ids):
            evaluation = detail.online_evaluation
            if not evaluation:
                continue
            for criterion in evaluation.criteria:
                if criterion.passed is False:
                    failing[criterion.name] += 1
                    print(f"{detail.id}  {criterion.name}  {criterion.score}  {criterion.reason}")
        print("most failed criteria:", failing.most_common(5))

        for i, item in enumerate(client.analytics.iter_feedback(**agent, feedback_score="negative")):
            print("negative feedback:", item.trace_id, item.feedback)
            if i >= 10:
                break

        runs = client.evaluations.list_runs(**agent)
        if runs.items:
            run = client.evaluations.get_run(runs.items[0].eval_run_id)
            print("latest eval run:", run.eval_run_id, run.agent_version, run.overall_score)
            for result in (run.results or [])[:10]:
                print("  ", result.example_id, result.auto_score, result.criterion_results)


if __name__ == "__main__":
    analyze()
