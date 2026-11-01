# CyberGuardian — Progress Tracker

Update this file after every meaningful implementation or specification change. Progress is sprint/exit-check based; do not invent calendar dates or mark a sprint complete before its exit check passes.

## Current Phase

- **Pre-implementation repository audit.** S0 (Foundations) has not been verified against the active source-code repository.
- The consolidated documentation pack has been prepared, but documentation preparation is not an implementation milestone and does not mean S0 has passed.

## Current Goal

- Inspect the active repository and determine which S0 foundation items already exist before creating or modifying implementation files.
- Establish a verified baseline for repository layout, pinned dependencies, configuration, Docker Compose services, unified log/database schemas, FastAPI admin login, dashboard placeholder, empty LangGraph nodes, and swappable local-LLM backend interface.

## Completed

- Reviewed the supplied CyberGuardian PRD, architecture, low-level design, memory specification, rules, sprint phases, Stage-1 report, presentation, and context-file templates.
- Consolidated the requirements previously distributed across six separate root-level documents into the six `context/` files.
- Updated `AGENTS.md` so it depends only on `README.md` and the six `context/` documents; removed its dependency on the old root-level specification files.
- Added a root `README.md` describing the product, documentation layout, and start procedure.
- Recorded unresolved requirements rather than guessing UI and implementation choices.
- No implementation milestone or sprint exit check is claimed as complete.

## In Progress

- Documentation structure is consolidated. The active software repository still needs to be inspected before S0 implementation status can be verified.

## Next Up

1. Inspect the actual repository tree and existing manifests, lockfiles, tests, Docker Compose files, environment/configuration files, and application code.
2. Compare each S0 task with the actual repository; mark items verified only after inspecting/running them.
3. Identify the first missing S0 feature unit and define its acceptance criteria.
4. Resolve only the technical decisions required for that unit.
5. Implement the missing unit, run the relevant checks, and update this tracker with exact commands and observed results.
6. Pass the S0 exit check: `docker compose up` works and a test alert posted through the API appears on the dashboard.

## Open Questions

### Blocks inspection / implementation setup

- **Active repository:** Where is the actual CyberGuardian source-code repository, and can the coding agent inspect it? The uploaded specifications and presentation materials do not prove which implementation code exists.
- **Frontend language:** Should the React + Vite dashboard use JavaScript or TypeScript?
- **Visual design:** What theme, visual direction, palette, typography, component library/styling approach, icon set, and responsive targets are approved? See `ui-context.md`.
- **Database access/migrations:** Which PostgreSQL access library/ORM and migration approach should be used? Not specified.
- **Enforcement implementation:** Should the service in front of Flask use Flask middleware or a reverse proxy? The technical specification leaves this open.
- **Local LLM runtime and models:** Which local inference backend and exact model identifiers will implement the swappable agent interface? The comparison model is to be selected at the start of S6.

### Can be decided in the relevant sprint

- **Auto-ban threshold:** default target is at least 90% precision on validation data; a lower target such as 80% is a fallback only if recall is too low, with the change recorded.
- **Tier-2 PR auto-close:** optional stretch; must never delete branches, commits, or files.
- **E4 scenario count:** start around 30 scenarios and add more if variance is high; preregister metrics, cases, and scoring before results are inspected.
- **Repository subdirectory layout:** determine after auditing existing code; do not impose a speculative structure.
- **Test/lint/type-check tooling:** inspect existing tooling and choose only where needed. Exact frameworks and command names are not prescribed.
- **Raw-log path and retention policy:** agree after checking storage constraints; raw and normalised files remain partitioned by run ID.
- **SSE reconnection behaviour:** `GET /stream` is specified for live updates; exact reconnect/replay semantics may need a decision if the existing repository does not define them.

## Architecture Decisions

Only decisions explicitly supported by the consolidated project specification are recorded here:

- The system has three major parts: Shift-left/GitHub, Platform, and Runtime/agentic SOC.
- Shift-left uses a private GitHub repository, self-hosted Docker runner, Qwen2.5-Coder 1.5B with soft prompt tuning, and a validation-calibrated threshold gate.
- Findings remain in GitHub. Merged snapshots include open findings for that commit and are sent to the API with a journal entry.
- Platform uses FastAPI, PostgreSQL + pgvector, and a React + Vite static dashboard.
- FastAPI is the only database writer.
- Dashboard access is one administrator login; password comes from environment configuration; network binding is localhost or isolated lab only.
- Runtime demo app is Flask; Python baseline is 3.10+.
- Runtime detector order is LightGBM first, Isolation Forest trained on normal traffic only, optional GRU later.
- Agent workflow is LangGraph with Triage, Investigator, Suggest, Reporter; agents are report-only.
- Auto-ban is detector-score-only, allowlist-aware, logged, revocable, and 15 minutes by default. Unknown anomalies never auto-ban.
- Memory has snapshots, operational records, journal, and knowledge base/notes; exact joins are used for code/operational facts; vector top-five is only for free text/knowledge.
- Neon is a development option; the final demo uses local PostgreSQL + pgvector.
- Raw/normalised logs are Parquet or JSONL files partitioned by `run_id`.
- All lab attacks run only in the isolated project Docker network.
- Final demonstration target is offline; runtime LLMs are local.

No additional technical choices are approved by this tracker. Confirm new choices with the owner and update the affected context file before implementation.

## Session Notes

- The context pack is intended to live at repository root as `AGENTS.md`, `README.md`, and `context/` containing exactly the six context files listed in `README.md`.
- User-managed PDFs, PPT/PPTX files, reports, diagrams, and presentation material belong in a separate folder of the owner's choice. This folder is outside the software implementation workflow; do not modify it unless asked.
- The former separate root-level specification documents are consolidated into the six context files. The updated project instructions do not depend on those old files being present.
- The actual source-code repository has not yet been inspected. Do not mark S0 started/completed or assume code is absent until the repository audit is performed.
