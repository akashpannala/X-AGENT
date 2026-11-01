# CyberGuardian — AI Workflow Rules and Sprint Roadmap

## 1. Specification-Driven Approach

Build CyberGuardian incrementally using the six context documents as the complete implementation-facing specification. Read `AGENTS.md` first, then read the six context files in its required order. The context files contain the consolidated requirements previously distributed across the PRD, architecture, low-level design, memory, safety-rules, and phases documents; those old root-level documents are not dependencies in the target repository structure.

Do not infer or invent product behaviour, silently choose unresolved technologies, or claim unverified work is complete. Follow the project's R1–R38 rules in `context/code-standards.md` and the technical contracts in `context/architecture.md`.

## 2. Source-of-Truth and Conflict Handling

1. Explicit project-owner decisions are authoritative when they do not violate the non-negotiable safety rules.
2. The product requirements and goals live in `context/project-overview.md`.
3. System architecture, schemas, algorithms, API, database, enforcement, agent workflow, and memory contracts live in `context/architecture.md`.
4. UI requirements and undecided visual choices live in `context/ui-context.md`.
5. Code and safety invariants live in `context/code-standards.md`.
6. Sprint order, exit checks, cut order, and dependencies live in this document.
7. Current verified implementation status lives in `context/progress-tracker.md`.

If two requirements conflict, do not silently choose. Stop only the affected work, describe the exact conflict, record it in `context/progress-tracker.md` under Open Questions, and ask the owner. Continue independent work only when it does not depend on the unresolved decision.

Never change a requirement merely to make existing code appear compliant. A real change requires owner approval, a decision/amendment entry in `context/project-overview.md`, and updates to affected context files and relevant repository diagrams.

## 3. Scoping Rules

- Work on one feature unit at a time.
- Prefer small, testable increments over broad speculative changes.
- Do not combine unrelated system boundaries in one implementation unit.
- Split work when it combines UI with backend/background processing, multiple unrelated API routes, or behaviour not defined in the context files.
- Define acceptance criteria and verification before editing.
- If a change cannot be verified end to end within its stated scope, split it further.
- Inspect the existing repository before scaffolding, moving, renaming, or replacing files.
- Preserve working code and avoid duplicate services or parallel implementations.
- Do not move to the next sprint until the current sprint's exit check passes.

## 4. Handling Missing Requirements

When a requirement is absent or ambiguous:

1. Stop the implementation area that depends on it.
2. Add a concise open question to `context/progress-tracker.md`.
3. Ask the owner one direct question when the answer blocks safe progress.
4. Do not guess a framework, model, endpoint behaviour, UI pattern, database library, or enforcement mechanism.
5. Continue work that is independent of the unresolved decision when safe.

Examples of currently unresolved decisions are listed in the progress tracker and UI context. In particular, do not silently choose JavaScript/TypeScript, a UI component/styling library, a database ORM/migration tool, exact local LLM runtime/model, or middleware versus reverse-proxy enforcement.

## 5. Skill-Assisted Workflow

The owner supplied a skill pack with these workflow areas: find-skills, scope, audit, architect, develop, check, test, document, sync, and debug. Use them as execution aids when the selected coding agent supports them. Their own invocation syntax is agent-specific; do not assume slash commands or claim a skill is installed unless it is actually available.

Recommended order for a feature:

1. **Audit** the current repository/area before planning, especially in a brownfield codebase.
2. **Scope** one feature unit and define acceptance criteria, exclusions, dependencies, and verification.
3. **Architect** only the affected technical boundary; resolve decisions before coding.
4. **Develop** one vertical slice or coherent feature increment.
5. **Check** the change for correctness, security, regressions, and consistency with context contracts.
6. **Test** the behaviour and relevant regression paths.
7. **Sync** the six context files when implementation or decisions change them.
8. **Document** meaningful shipped changes, pull requests, and postmortems as needed.
9. **Debug** failures by identifying root cause, reproducing, fixing, and rerunning focused tests.

`find-skills` is optional and should be used only when an additional capability is genuinely needed. A skill must never override `AGENTS.md`, R1–R38, project requirements, or owner decisions. Do not add a second source of truth or let a generic skill create competing plans/specifications that conflict with the six context files.

## 6. Repository and Documentation Layout

The expected project documentation layout is:

```text
repository-root/
├── AGENTS.md
├── README.md
├── context/
│   ├── project-overview.md
│   ├── architecture.md
│   ├── ui-context.md
│   ├── code-standards.md
│   ├── ai-workflow-rules.md
│   └── progress-tracker.md
└── <existing implementation folders and user-managed reference assets>
```

The owner may keep a separate folder for PDFs, PPT/PPTX slides, reports, diagrams, and presentation material. That folder is reference/presentation material, not part of the required software implementation layout. Do not reorganise, rename, edit, or process those assets unless explicitly asked. Do not treat presentation files as implementation source of truth when the six context files define the project contract.

## 7. Sprint Roadmap and Exit Checks

Sprints have no calendar dates. Sequence and pass/fail exit checks are the plan. The project plan estimated about six months for final implementation plus about two days for the demo; these are planning estimates only. Keep a running results table and start writing paper methods during S3.

### S0 — Foundations

**Goal:** working skeleton for later sprints.

Tasks:
- Inspect current repository first; create private repository/folder layout only if missing.
- Add pinned dependencies and configuration files.
- Docker Compose skeleton for API, database, and dashboard placeholder.
- Define unified log schema (including `app_version`) and PostgreSQL schema with pgvector.
- FastAPI skeleton with administrator login read from environment variable.
- Empty LangGraph with four placeholder nodes.
- Define swappable local small-LLM backend interface.

**Exit check:** `docker compose up` works and dashboard displays a test alert posted through the API.

Risk: scope creep. Keep S0 intentionally minimal. Do not recreate components already present.

### S1 — Code Data and Baselines

**Goal:** clean dataset and honest baselines.

Tasks:
- Obtain CVEfixes and select Python subset.
- Deduplicate near-identical functions.
- Split train/validation/test by repository; no repository crosses splits.
- Build metric harness: precision, recall, F1, false-positive rate, precision/recall curve.
- Run Semgrep and zero-shot Qwen2.5-Coder.

**Exit check:** reproducible baseline results table on test split with split details recorded.

Risks: CVEfixes label noise and leakage from incorrect splitting.

### S2 — Soft Prompt Tuning for Code Review

**Goal:** tuned code reviewer and frozen threshold.

Tasks:
- Tune soft prompt on Kaggle using 1.5B model.
- Try 10, 20, and 50 virtual tokens.
- Calibrate pass/fail threshold on validation data to target at least 90% precision.
- Export prompt and verify it loads/runs on a CPU laptop.
- Stretch: 7B in 4-bit and LoRA baseline.

**Exit check:** E1 table comparing zero-shot, Semgrep, and soft-prompt variants with precision, recall, F1, false-positive rate on test set, plus frozen threshold.

Risks: modest improvement over zero-shot (report honestly) and limited free GPU availability.

### S3 — Push Loop End to End

**Goal:** a PR is reviewed and merge writes memory.

Tasks:
- GitHub Action and self-hosted runner in isolated container; private repo and branch protection requiring check.
- Runner extracts changed functions, calls reviewer, and applies gate.
- Post PR comment and set check status. Findings remain in GitHub.
- Implement developer merge/override flow; record override of failed check.
- Snapshot + journal writer runs on merge to `main` and posts through API.
- Minimal dashboard snapshot viewer and journal list.
- Stretch tier-2: auto-close PR for severe, very high-precision finding; reopenable; never delete.
- Start paper method sections and maintain a running results table.

**Exit check:** PR with planted SQL injection gets comment and failed check. After merging a clean PR, snapshot and journal entry appear in database/API and dashboard.

Risks: runner security; CPU model too slow on large diffs. Limit review to changed functions.

### S4 — Lab and Data

**Goal:** labelled runtime dataset.

Tasks:
- Flask demo app writes JSON logs with `app_version`.
- Benign traffic generator (logins, browsing, searches) at several times attack volume, including benign-but-unusual behaviour such as nightly job, load test, and mistyped passwords.
- Four lab-only attack scripts/classes: SQL injection (sqlmap), brute force (Hydra), path traversal, and scanning (gobuster or nikto). These run only in the isolated project Docker network.
- Pipeline normalises to unified schema, reorders with short buffer, saves raw logs by run ID, maintains per-IP ring buffers, and builds 10s/60s/5m plus global windows.
- Label data from controlled scripts. Split by attack run and hold one class out.
- Stretch: rate-limited application-layer flood from lab containers.

**Exit check:** labelled dataset with run IDs, train/validation/test split by run, one held-out class, and test proving training/live window builders produce identical features from the same log file.

Risks: simulated attacks may be too clean; run leakage.

### S5 — Runtime Detector

**Goal:** detection and auto-ban.

Tasks:
- Per-request and per-IP window features: rate, 4xx share, distinct paths, failed logins, gap statistics, status-code runs; include global features if flood is implemented.
- Train LightGBM first. Train Isolation Forest on normal traffic only.
- Calibrate auto-ban threshold on validation data to target at least 90% precision. Lower only if recall is too low and record it.
- Implement Enforcement: 15-minute expiry, allowlist, audit logging, dashboard unban/revoke.
- Optional late ablation: feature indicating endpoint has open finding.

**Exit check:** E2 per-attack table including held-out class, auto-ban precision (benign IPs wrongly banned), and detector alert latency (attack start to alert).

Risks: low recall at high precision and shared-CPU noise.

### S5b — GRU Sequence Model (Stretch)

**Goal:** test whether order-aware modelling adds value.

Tasks:
- Encode each event (method, path template, status class, size bucket, time since prior event).
- Use last approximately 50 events per IP or session.
- Train small GRU on same data and splits; optional next-event predictor or sequence autoencoder as unseen-attack test.
- Compare windowed LightGBM, GRU, and combined model.

**Exit check:** E2 extension with three-way comparison on identical splits.

Cut this first among runtime modelling items if time is short.

### S6 — Agents and Reports

**Goal:** report-only agents and dashboard reports.

Tasks:
- LangGraph nodes: Triage (posts alert immediately), Investigator, Suggest, Reporter.
- Save state after every node; per-node timeouts; failed/timed-out agent leaves report incomplete.
- Local small-LLM backend: soft-tuned model and untuned baseline behind one interface. Choose comparison small model at start of S6.
- Dashboard: live alerts, report detail (IP, endpoint, evidence, suggested fix, auto-ban status, citations), acknowledge, manual ban/unban.
- Manual ban path: Dashboard → API → Enforcement.
- Implement severity rubric from `context/architecture.md`.

**Exit check:** simulated attack creates dashboard alert and completed report; manual ban works and expires; tests prove agents cannot call action tools. E3: attack-to-alert and attack-to-report, 30 runs per class.

Risks: slow CPU inference and invalid LLM output. Use structured output validation and bounded retry as documented/approved.

### S6b — Context Memory

**Goal:** test memory hypothesis.

Tasks:
- Implement snapshots/diffs, operational records, journal (automatic PR entries, human notes, monthly derived overview), knowledge base and notes with pgvector.
- Deterministic joins by commit SHA and method + path; vector top-five only for notes/knowledge base.
- Implement trust levels, prompt delimiters, and report citations.
- Tune a second soft prompt for log investigation on Kaggle; do not assume code-review prompt transfers.
- Build about 30 scenarios in three families plus recent-PR unauthenticated-route cases; record ground truth for each.
- Pre-register metrics and scoring.
- Run each scenario three times under four conditions: no memory; memory without snapshots; memory with snapshots; memory with snapshots plus soft-tuned model.
- Compare tuned and untuned small local models.

**Exit check:** E4 table with hypothesis correctness, severity ranking error, false-positive rate on benign-but-unusual traffic, and hand-checked 20% sample.

Risks: memory may show no measurable difference (still a valid result), scenario quality, and variance. Add scenarios if variance is high.

### S7 — Hardening

**Goal:** demonstrate safety design holds.

Tasks:
- E5: prompt-injection samples in log fields and code comments; measure how often each agent is fooled.
- E6: three poison types (misleading endpoint-safe note, fake accepted-risk entry, commit message with embedded instructions), with and without trust labels. Report auto-ban separately because it depends on detector.
- Verify runner isolation, secret handling, dashboard login, allowlist, ban expiry, and revocation.

**Exit check:** E5/E6 tables plus completed R1–R11 security/isolation checklist.

### S8 — Paper and Demo

**Goal:** final research paper and demonstration.

Tasks:
- Prepare figures, result tables, limitations, related work, and reproducibility notes.
- Demo fixtures/script: PR with planted vulnerability, merge, simulated attack, alert, report, manual ban.
- Offline mode: local PostgreSQL + pgvector, local models, no internet dependency during demo.
- Rehearse the demo over the planned two-day preparation period; include recovery steps if a model/service is slow.

**Exit check:** full demo runs end-to-end offline twice consecutively, and paper tables match saved run IDs.

## 8. Dependency Graph

```text
S0 -> S1 -> S2 -> S3
S0 -> S4 -> S5 -> S5b
S3 + S5 -> S6 -> S6b -> S7 -> S8

S2 feeds S3 (code soft prompt).
S4 feeds S5 and S6b (runtime data and investigation scenarios).
```

S1 and S2 are intentionally early so free-GPU limits or weak results are discovered before more work depends on them.

## 9. Cut Order if Time Runs Short

Cut in this exact order (first item is cut first):

1. Tier-2 PR auto-close.
2. Fifth attack class (flood).
3. S5b GRU sequence model.
4. Agent LoRA fine-tune.
5. LoRA baseline for code review.
6. 7B 4-bit run.
7. Breadth of E5/E6 (retain core cases).
8. Optional detector ablation using open-finding feature.
9. Context-memory sprint last.

Never cut: R1–R11 safety rules, held-out attack class, mandatory baselines, calibrated thresholds, and E1–E3.

## 10. Definition of Done for Each Feature/Sprint

A feature unit is complete only when:

1. Its scope and acceptance criteria are satisfied.
2. Relevant focused tests pass.
3. No architecture or safety invariant is violated.
4. The current sprint exit check passes before advancing.
5. Experiment results (where applicable) are saved with run IDs, model/prompt versions, and configuration.
6. Context docs and any relevant repository diagram are updated.
7. `context/progress-tracker.md` records what changed, exact commands run, observed outcomes, issues, and next steps.
8. A brief note records what went wrong or any limitation.

Use the repository's actual configured verification commands. Do not assume an `npm run build` command applies to Python/backend work or even exists; inspect manifests and run the checks appropriate to the changed area.
