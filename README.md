# CyberGuardian

CyberGuardian is a self-hosted hybrid cybersecurity platform that connects **shift-left code auditing** with **runtime attack detection and AI-assisted, report-only incident investigation**. A shared context-memory layer carries application knowledge from development into runtime investigations.

> **Project status:** Starting from scratch. The implementation has not been verified yet. Do not interpret the architecture or roadmap as evidence that components are already built.

## Architecture

The diagram below is the project architecture supplied by the project owner. It shows the three connected areas: Shift-left, Platform, and Runtime.

![CyberGuardian system architecture](assets/cyberguardian-architecture.webp)

### Architecture at a glance

1. **Shift-left — GitHub:** A private GitHub repository triggers a self-hosted Docker CI runner. The code-review stage uses Qwen2.5-Coder with a soft prompt and a calibrated threshold gate. Review results are returned to the pull request. A merged change produces an application snapshot and journal entry.
2. **Platform — FastAPI and context database:** FastAPI is the central API and the only component that writes to PostgreSQL + pgvector. The React + Vite dashboard uses the API to display alerts, reports, evidence, suggested fixes, snapshots, journal entries, and permitted human controls.
3. **Runtime — isolated lab and SOC:** Lab traffic reaches the Flask demo application. Its JSON logs pass through a normalisation and window-feature pipeline into the ML detector. Alerts can trigger the LangGraph investigation/reporting workflow. Enforcement remains separate from the LLM agents.
4. **Shared context memory:** Snapshots, journal entries, incidents, reports, and security knowledge help runtime investigation use application-specific development context.

### Critical safety boundary

- LLM agents are **report-only**. They cannot execute shell commands, modify files, or issue bans.
- Automatic bans can be initiated only by the numeric ML detector under the documented calibrated-score and allowlist rules. The documented default ban duration is 15 minutes.
- Manual ban/unban actions originate from a human through the dashboard and FastAPI.
- Simulated attacks must remain inside the project's isolated lab and target only the project's own demo application.

For the full component responsibilities, data flows, schemas, feature construction, memory model, failure behaviour, and deployment constraints, read [`context/architecture.md`](context/architecture.md).

## Repository structure

The repository starts from scratch. The implementation directories and service layout must be established only after the initial repository audit and the S0 foundation plan; do not assume that placeholder folders or services already exist.

```text
CyberGuardian/
├── AGENTS.md
├── README.md
├── context/
│   ├── project-overview.md
│   ├── architecture.md
│   ├── ui-context.md
│   ├── code-standards.md
│   ├── ai-workflow-rules.md
│   └── progress-tracker.md
├── <implementation directories to be agreed after repository audit>
└── <owner-managed folder for PDFs, PPT/PPTX, reports, and presentation material>
```

The presentation/reference folder is owner-managed. It is not part of the application, build, test, or implementation workflow. Do not reorganise or modify it unless explicitly asked.

## Documentation guide

The six files under `context/` are the consolidated, implementation-facing project specification.

| File | Purpose |
|---|---|
| [`project-overview.md`](context/project-overview.md) | Product definition, problem, goals, users, requirements, scope, research experiments, metrics, assumptions, and open product decisions. |
| [`architecture.md`](context/architecture.md) | System architecture, component responsibilities, data flows, schemas, algorithms, API/database contracts, enforcement, agents, and context memory. |
| [`ui-context.md`](context/ui-context.md) | Dashboard requirements, states, safety-aware presentation, and visual decisions awaiting owner approval. |
| [`code-standards.md`](context/code-standards.md) | Mandatory engineering, security, trust-boundary, data, modelling, and testing rules (R1–R38). |
| [`ai-workflow-rules.md`](context/ai-workflow-rules.md) | Specification-driven workflow, skill-assisted process, S0–S8 roadmap, sprint exit checks, dependencies, cut order, and definition of done. |
| [`progress-tracker.md`](context/progress-tracker.md) | Verified implementation state, current goal, completed/in-progress work, open questions, decisions, and session notes. |

`AGENTS.md` is the instruction entry point for OpenCode and other compatible coding agents. It tells the agent what to read, how to work, when to ask questions, and which safety rules are non-negotiable. The six context documents contain the project specification; `README.md` is the human-facing project introduction and navigation page.

The prior standalone `prd.md`, `phases.md`, `rules.md`, `memory.md`, `design.md`, and `architecture.md` files are not required. Their relevant project content has been consolidated into the six `context/` documents.

## Recommended spec-driven development flow

Yes, use a specification flow. It is especially important because this project has several interacting services, research experiments, and strict security boundaries. Keep it lightweight: **do not create a second competing roadmap or duplicate the six context documents.**

For each feature or work unit:

1. **Read context:** Follow `AGENTS.md`; inspect the relevant requirements, architecture, UI, standards, roadmap, and progress sections.
2. **Audit before changing:** Inspect the actual repository, existing files, manifests, tests, and service boundaries. Since the project is starting from scratch, verify that state rather than assuming it.
3. **Scope:** State the problem, in-scope/out-of-scope work, dependencies, and observable acceptance criteria.
4. **Specify and clarify:** Describe the proposed design, affected components/data/API contracts, failure cases, security implications, and tests. Ask the owner about any decision not answered by the context. Do not silently choose technologies or behaviour that the documents leave open.
5. **Approve, then implement:** Wait for owner approval when a material architecture, security, product, or unresolved technology decision is required. Implement one small feature unit at a time.
6. **Verify:** Run focused tests and the relevant sprint exit checks. Report exact commands and observed outcomes; never claim unrun tests passed.
7. **Synchronise:** Update `context/progress-tracker.md` and any context document whose confirmed specification changed. Keep the README aligned with stable, user-facing project facts.

A short feature plan can live in the task/PR discussion or a temporary implementation note. Add a permanent specification file only when a feature introduces a substantial, lasting contract that cannot reasonably live in the existing six context documents.

## Getting started

The project is starting from scratch, so the first engineering activity is a **repository audit and S0 foundation plan**, not immediate feature scaffolding.

1. Open the repository in OpenCode and confirm it loads the root [`AGENTS.md`](AGENTS.md).
2. Read the six `context/` documents and inspect the actual repository tree (including manifests, lockfiles, tests, environment examples, and Docker configuration, if present).
3. Compare verified repository state with the S0 requirements and exit checks in [`context/ai-workflow-rules.md`](context/ai-workflow-rules.md).
4. List missing foundations, blockers, and unresolved owner decisions. Ask questions before making decisions the specification leaves open.
5. Propose the S0 implementation plan with acceptance criteria; begin implementation only after the plan and any material decisions are agreed.

Do not copy generic installation commands into this README until the actual stack, manifests, and run commands have been established and tested.

## Technology overview

The documented target stack includes:

- **Code review:** Qwen2.5-Coder 1.5B, soft-prompt tuning, CVEfixes, and Semgrep baseline.
- **Platform:** FastAPI, PostgreSQL + pgvector, and React + Vite.
- **Runtime application and detection:** Flask, Python log pipeline, LightGBM, and Isolation Forest; GRU is optional/stretch work.
- **Agent workflow:** LangGraph with Triage, Investigator, Suggest, and Reporter stages, using a local small-LLM backend behind a swappable interface.
- **Operations:** Docker Compose and an isolated lab network.

The project documents intentionally leave some choices open, including frontend language, UI styling/component library, ORM/migration tooling, local LLM inference runtime/model, and exact enforcement implementation. Confirm these with the owner before selecting them.

## Scope and research

CyberGuardian is both a software prototype and a research project. The project roadmap and experiments are defined in [`context/project-overview.md`](context/project-overview.md) and [`context/ai-workflow-rules.md`](context/ai-workflow-rules.md). Planned metrics are not achieved results. Report only measurements produced by completed, reproducible experiments.

## Project progress

Use [`context/progress-tracker.md`](context/progress-tracker.md) as the record of verified implementation progress. Do not infer that a component exists because it appears in the architecture diagram or documentation. Update the tracker after meaningful implementation work and record the exact verification performed.
