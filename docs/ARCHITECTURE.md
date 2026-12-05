# ChangeRadar Architecture

## Target system overview

This diagram shows the eventual GitHub-integrated system. The MVP deployment
below deliberately omits several of these services until they are needed.

```mermaid
flowchart LR
    Dev[Developer opens or updates a PR]
    GH[GitHub]
    Hook[Webhook/API service]
    Queue[(Redis job queue)]
    Worker[Python analysis worker]
    Repo[PR source snapshot]
    Analyzer[Dependency analyzer]
    Impact[Impact and risk engine]
    DB[(PostgreSQL)]
    Comment[GitHub Check Run / PR comment]
    UI[Next.js dashboard]

    Dev --> GH
    GH -->|pull_request webhook| Hook
    Hook -->|verify signature, save job| DB
    Hook -->|enqueue analysis| Queue
    Queue --> Worker
    Worker -->|fetch base/head and changed files| GH
    Worker --> Repo
    Repo --> Analyzer
    Analyzer -->|dependency graph| Impact
    Impact -->|affected modules, score, explanation| DB
    Worker -->|publish result| Comment
    GH --> Comment
    UI -->|authenticated API requests| Hook
    Hook -->|analysis and graph data| DB
    DB --> Hook
    Hook --> UI
```

## Components

- **GitHub App** receives repository permissions and webhook events. Use the
  smallest required permissions: read repository contents and pull requests,
  plus write checks or pull-request comments to publish results.
- **API service** will handle GitHub webhooks and dashboard requests. It will
  verify webhook signatures and persist PR/analysis state. In the MVP, a
  FastAPI background task starts the analysis instead of a separate queue.
- **Redis queue** is a future option for buffering analysis jobs and retrying
  failures when a single-service background task is no longer sufficient.
- **Python analysis worker** will fetch the PR's exact base and head revisions,
  invoke the analyzer, store results, and publish a GitHub Check Run or
  comment. It can reuse the project's `graph`, `diff`, `impact`, and `report`
  modules.
- **Analyzer** currently parses Python source with `ast`, compares changed
  lines with symbols, and traverses reverse dependencies to find potentially
  affected symbols and files. It does not execute repository code. It reports
  a 0–100 risk score based on impact confidence, selected tests, change history,
  and risk-sensitive file paths.
- **PostgreSQL** stores repository installations, pull requests, analysis
  status/results, graph data, and user feedback.
- **Next.js dashboard** displays PR history, risk details, and an interactive
  dependency/impact graph. It reads through the API service rather than
  connecting directly to the database.

## Planned end-to-end data flow

1. A developer opens, reopens, or updates a PR. GitHub sends a
   `pull_request` webhook to the API service.
2. The API service validates the webhook signature, records the event, and
   creates or reuses an analysis job keyed by repository, PR number, and head
   commit SHA. It returns success promptly and queues the job.
3. A worker claims the job and fetches PR metadata, changed files, and the
   source at the recorded base/head SHAs using the GitHub App installation
   token.
4. The analyzer builds or loads the dependency graph, identifies changed
   nodes, and computes reverse-reachable dependents. It then calculates the
   risk score and produces an explanation with the main contributing factors.
5. The worker stores the graph and analysis result, marks the job complete,
   and publishes a Check Run or updates the bot's PR comment. Failed jobs are
   marked failed with an actionable error and can be retried.
6. The dashboard requests the saved analysis through the API and renders the
   risk summary, affected modules, graph, and prior analyses.

## Implementation status and phases

| Component | Status |
|---|---|
| Dependency analyzer (`graph`, `diff`, `impact`, `report`) | Built: Python symbol graph, changed-symbol mapping, blast radius, and Markdown/JSON output |
| Risk score and weighted signals | Built: 0–100 score with Low/Medium/High labels and reasons |
| API service, GitHub webhook, and PR result/comment | Phase 4 |
| Worker, Redis queue, and PostgreSQL | Phase 4–5 if needed; not required for the first MVP |
| Next.js dashboard | Phase 5 |

The current deliverable is a local CLI analyzer, not a deployed GitHub
integration. In particular, it does not yet persist analyses or post PR
comments.

## MVP data flow

1. A FastAPI endpoint accepts a repository/PR analysis request and schedules a
   background task.
2. The task fetches or reads the PR revisions, then calls the existing Python
   analyzer.
3. The task saves the result in SQLite and returns or exposes the report to the
   client.
4. Add GitHub webhook delivery and PR comments in Phase 4; move work to a
   durable queue and separate worker only when reliability or load requires it.

## Operational and safety requirements

- When API persistence is added, key each analysis by the repository and exact
  base and head commit SHAs so results cannot be confused across PR updates.
- When webhook delivery and PR comments are added, make processing idempotent:
  the same repository, PR, and head SHA should not create duplicate analyses
  or comments.
- Treat repository contents as untrusted input. Parse source without executing
  project code, and clean up temporary checkouts.
- Keep GitHub credentials and webhook secrets outside source control, and
  scope installation tokens to the repository and permissions required.
- Track queued, running, completed, and failed states so the dashboard and PR
  check can distinguish "still analyzing" from "no risk found."

## Suggested MVP deployment

Start with one FastAPI service, an in-process background task, and SQLite. Keep
the analyzer as the existing Python package and rebuild the graph for each
analysis; graph caching is unnecessary for the MVP. This avoids separate
worker deployment, Redis, PostgreSQL, and a Next.js dashboard at the start.
Introduce those components only when a concrete reliability, scale, or product
need justifies them.
