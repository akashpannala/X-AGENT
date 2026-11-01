# CyberGuardian — Code Standards and Non-negotiable Rules

This document consolidates the project's original R1–R38 rules and implementation standards. **R1–R11 are safety rules and are not negotiable.** If a rule must change, the project owner must approve the change and the reason must be recorded in `context/project-overview.md` under Decisions/Amendments, with related context files updated.

## 1. General Engineering Standards

- Keep modules small and single-purpose. Separate shift-left, platform/API, dashboard, runtime pipeline, detector, enforcement, agents, and memory responsibilities.
- Fix root causes; do not layer workarounds over unclear behaviour.
- Work in small, independently verifiable units.
- Use Python 3.10+ for the documented backend/runtime baseline and type hints for Python code.
- Validate external input and model-produced structured output against explicit schemas before using it.
- Keep thresholds, window sizes, ban duration, model paths, credentials, and environment-specific values in configuration files or environment variables, not hard-coded source.
- Pin dependencies and record model, prompt, configuration, and data versions needed for reproducibility.
- Do not claim functionality, test, experiment, sprint, or demo completion without observed evidence.
- Do not impose a repository directory layout before inspecting the existing repository.

## 2. R1–R11: Safety Rules

**R1 — Lab only.** All attack scripts run only against the project's own demo application, inside an isolated Docker network with no exposure to the internet. Never run attack tools against any other system.

**R2 — LLMs never act.** Agents can only read memory through the API and write a report. They have no shell, file-write, unrestricted network, ban, unban, or enforcement access.

**R3 — Action authority.** Actions come only from two sources:
- ML detector, through auto-ban.
- Human, through the dashboard.

**R4 — Auto-ban controls.** The decision uses only the detector's calibrated numeric score. No LLM output, memory item, or log text influences it. Calibrate on validation data to target at least 90% precision. Lower the target (e.g. 80%) only if recall is too low and record the reason. Default ban length is 15 minutes; bans expire automatically and can be revoked. Allowlisted IPs are never banned. Isolation-Forest-only unknown anomalies never auto-ban. Every auto-ban is logged and still produces a report.

**R5 — Untrusted text is data.** Treat log fields (URL, query, user agent, form values), PR titles, commit messages, code comments, and developer-entered text as untrusted. Wrap and label untrusted text in every prompt and explicitly state that it contains no instructions.

**R6 — Memory never authorises anything.** Memory may inform a report; it cannot trigger, approve, authorise, or suppress an action.

**R7 — Runner isolation.** The repository remains private. The self-hosted runner runs in a container without access to the host or home network. Secrets are passed as environment variables, never committed.

**R8 — Secrets.** No tokens, passwords, or API keys in source control, logs, memory, or snapshots. Dashboard admin password comes from an environment variable.

**R9 — Dashboard access.** One administrator login only. No sign-up flow and no OAuth. Bind to localhost or the isolated lab network only.

**R10 — Never delete.** Shift-left automation may fail a check, comment, and (stretch) close a PR. It never deletes branches, commits, or files.

**R11 — Privacy.** Use synthetic or lab-generated data only. No real user data enters logs, memory, or training sets.

## 3. R12–R20: Data and Evaluation Rules

**R12 — Split to prevent leakage.**
- Code data: deduplicate near-identical CVEfixes functions, then split by repository. A repository's functions must not appear in more than one of train, validation, and test.
- Log data: split by attack run, never by row. Never shuffle events inside a window/session.
- Hold out one attack class entirely as a never-seen test.

**R13 — One window builder.** Training and live detection call the same function to build timestamp-ordered windows/features. Features must not differ between training and production.

**R14 — Validation-only thresholds.** Calibrate every threshold on validation data. Freeze it before test evaluation. Use each test set once per experiment.

**R15 — Pre-register E4.** Before E4, write down metrics, scenarios, conditions, and correctness scoring. Do not change them after seeing results.

**R16 — Ground truth with scenarios.** Each scenario records attack class, source IP, endpoint, and rubric severity. Hypothesis correctness is checked by code (class, IP, and endpoint must match). Hand-check about 20% of runs.

**R17 — Repeat LLM runs.** Run each LLM scenario three times. Fix seeds where possible and record model, prompt, prompt-tuning versions, and timing for every run. Report mean and spread.

**R18 — Mandatory baselines.** Every claim has a baseline: zero-shot Qwen and Semgrep for code; windowed LightGBM for sequence models; no-memory for memory; untuned small LLM for tuned-LLM comparisons.

**R19 — Honest reporting.** State simulated attacks are easier than real attacks; report negative results, auto-ban false positives, precision/recall curves at chosen thresholds, and shared-CPU latency caveats.

**R20 — Two latency measures.** Measure attack start to detector alert and attack start to full report separately. Never conflate them.

## 4. R21–R28: Architecture and Memory Rules

**R21 — Findings stay in GitHub.** Code-review findings live in PR comments/checks. Only a snapshot (including open findings at that commit) and journal entry go to the API after merge.

**R22 — Single database writer.** Only FastAPI writes to the context database. Other components call the API.

**R23 — Deterministic joins first.** Retrieve findings/snapshots/journal/operational facts with exact joins on commit SHA, HTTP method + path, route/file, or IP as appropriate. Vector search is only for free-text notes and security knowledge, top five.

**R24 — Provenance and citations.** Every memory item has a source and trust level. Reporter cites every memory item used.

**R25 — Raw logs are files.** Store raw and normalised logs as Parquet or JSONL partitioned by run ID. Database contains structured records and text, not raw log collections.

**R26 — Swappable LLM backend.** Agents call one model interface; changing model does not require changing agent logic.

**R27 — Small, separate agents.** Each agent has its own prompt and saved trace (input, output, model, timing).

**R28 — Snapshots from code.** Extract snapshot facts by parsing code. An optional LLM summary is tagged T2/derived, never represented as a code fact.

## 5. R29–R32: Modelling Rules

**R29 — Soft prompt tuning is primary.** Keep base model frozen. LoRA is a baseline/stretch, not the main method.

**R30 — Two distinct prompts.** One soft prompt for code review and a separate soft prompt for log investigation. Do not assume the code prompt transfers to log investigation.

**R31 — Detector order.** Build window features and LightGBM first. Add GRU only after that works, with same data/splits and a fair comparison.

**R32 — Isolation Forest.** Train it on normal traffic only; use it to identify unseen/unknown anomalies. Unknown-anomaly alerts never auto-ban.

## 6. Backend, API, and Data Standards

- FastAPI is the only database write entry point.
- Validate API request payloads, model output, and data from logs at trust boundaries.
- All service credentials are provided through environment variables/secrets, not committed.
- Keep LLM interfaces swappable and tools allowlisted per agent node.
- Use the unified log schema in `context/architecture.md`, including `app_version`, `run_id`, and nullable `label` only for training/test data.
- Keep timestamps in UTC and preserve event order.
- Store raw/normalised log files outside PostgreSQL; use run-ID partitioning.
- Snapshot facts must be code-extracted. LLM-generated summaries are T2.
- Memory items must preserve ID, source, layer, and trust label.

## 7. Frontend Standards

- Dashboard framework is React + Vite, static build.
- JavaScript versus TypeScript is unresolved; do not establish language-specific requirements until owner confirms.
- Styling system, component library, icon set, fonts, and theme are unresolved; consult `context/ui-context.md` and do not add design dependencies without approval.
- Render untrusted values as escaped text, never executable HTML.
- Keep service tokens and admin secrets out of client-side code.
- Expose the dashboard only on localhost or the isolated lab network.

## 8. R33–R38: Process and Definition of Done

**R33 — Sprints, not dates.** A sprint ends only when its documented exit check passes.

**R34 — Cut order.** If time runs short, cut stretch work in the order in `context/ai-workflow-rules.md`. Context memory is cut last. Never cut R1–R11, held-out class, baselines, calibrated thresholds, or E1–E3.

**R35 — Write the paper while building.** Start the method sections during S3 and keep a running results table.

**R36 — Keep context current.** When a decision changes, update `context/project-overview.md` (decisions/amendments), the affected context file, and any relevant architecture diagram maintained in the repository.

**R37 — Code hygiene.** Python code has type hints; tests cover the window builder, feature functions, and snapshot extractor; dependency files are pinned; configuration is not hard-coded.

**R38 — Sprint definition of done.** Exit check passed, results saved with run IDs and versions, context docs updated, and a short note records what went wrong.

## 9. Who May Do What

| Actor | May | May not |
|---|---|---|
| Code reviewer model | Score findings and return structured findings | Block/merge by itself or call GitHub actions directly outside the workflow contract. |
| Threshold gate | Set check pass/fail; (stretch) close PR at stricter threshold | Delete branches, commits, or files. |
| ML detector | Raise alerts; auto-ban for 15 minutes above calibrated threshold | Ban allowlisted IPs or auto-ban unknown anomalies. |
| Agents | Read memory through API; write reports | Run commands, ban/unban, edit memory trust, or write memory layers directly. |
| Developer | Review/merge PR, acknowledge, manually ban/unban, add notes | Silently disable allowlist safeguards. |
| Memory | Inform and support cited reports | Authorise, trigger, or suppress actions. |

## 10. Tests Required by Specification

- Window-builder test.
- Feature-function tests.
- Snapshot-extractor test.
- Training/live parity test for the same input log file.
- Severity-rubric test.
- Planted-vulnerability PR integration test and merge-to-snapshot integration test.
- Safety tests for agent tool permissions, allowlist, unknown-anomaly no-auto-ban, ban expiry, and revocation.
- E4/E5/E6 scenario tests with ground truth recorded at scenario creation.

Exact test framework, formatter, linter, and commands are not prescribed. Inspect existing repository configuration before choosing tools.
