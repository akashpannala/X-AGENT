# CyberGuardian — Project Overview and Product Requirements

**Status:** Development-stage plan, v1.0  
**Project owner:** Akash (solo project; a second laptop may be available for an optional measurement)  
**Deliverables:** A research paper and a working end-to-end demonstration  
**Planning model:** Dateless sprints. Sprint order and exit checks, not calendar dates, determine progress. The original planning estimate was about six months for the final project plus about two days for demo preparation; this is an estimate, not a schedule commitment.

## 1. Overview

CyberGuardian is a self-hosted cybersecurity platform that connects security during software development with security monitoring after deployment. Its **shift-left** component reviews changed Python code in GitHub pull requests using Qwen2.5-Coder with a trained soft prompt. Its **runtime** component analyses logs from an isolated Flask demonstration application, detects suspicious behaviour with machine-learning models, and orchestrates report-only LLM agents to investigate alerts. A shared context-memory system carries application facts, open findings, operational history, developer notes, and security knowledge from development time into runtime investigation.

The platform has three cooperating parts:

1. **Shift-left / GitHub:** review each pull request, publish findings as a PR comment and check, and write an application snapshot plus journal entry after merge.
2. **Platform:** FastAPI, PostgreSQL + pgvector, and a React + Vite dashboard provide the controlled data and operator interface.
3. **Runtime / agentic SOC:** a Flask lab app produces logs; a pipeline builds behavioural windows; an ML detector raises alerts and may auto-ban; four report-only agents investigate and produce a cited report for a human operator.

The central research contribution is the auditable connection between code-time knowledge and runtime incident investigation. Whether that memory measurably improves reports is a hypothesis tested in E4, not an assumed result.

## 2. Problem Statement

1. Static code analysis and runtime monitoring are commonly operated as separate systems and do not share what they learn.
2. Runtime alerts can be noisy and lack code context, leaving a human to identify the affected route, its known weaknesses, and the likely fix.
3. The reasoning behind design and security decisions can be lost when developers leave.
4. LLM-based agents may encounter attacker-controlled text in logs, code comments, PR titles, or memory. Giving such agents enforcement authority would create an avoidable prompt-injection risk.
5. Sending source code and runtime logs to hosted LLM services can expose private information.

## 3. Goals

- **G1 — Code review:** detect vulnerabilities in changed Python code on pull requests. Calibrate the pass/fail threshold on validation data to target at least 90% precision.
- **G2 — Runtime detection:** detect four core web-attack classes (SQL injection, brute force, path traversal, and scanning), and evaluate generalisation to one attack class withheld from detector training.
- **G3 — Useful reports:** turn each alert into a report containing the hypothesis, source IP, affected endpoint, severity, evidence, suggested fix, auto-ban status, and citations for every memory item used.
- **G4 — Memory evaluation:** test whether development-time snapshots, journal entries, operational records, and security knowledge improve investigation quality.
- **G5 — Safe agents:** keep LLM agents unable to execute commands or change enforcement. An injected prompt may at worst mislead report text; it must not directly cause a security action.
- **G6 — Self-hosting and privacy:** keep code, logs, models, and agent inference on the owner's machines during operation. Kaggle is reserved for offline soft-prompt tuning; Neon may be used as a development database, while the final demo uses local PostgreSQL + pgvector.

## 4. Users and Their Needs

| User | Need |
|---|---|
| Developer / operator (project owner) | Clear PR feedback, runtime alerts and reports, manual ban/unban, acknowledgement, and a place to record decisions. |
| Reviewer, guide, or paper reader | Reproducible experiments, honest limitations, and a reliable end-to-end demonstration. |
| Future developer / new staff member | Snapshots and a journal that explain application structure and why decisions were made. This is a qualitative use case, not a scored E4 outcome. |

## 5. Functional Requirements

### 5.1 Shift-left code review

- **FR-S1:** trigger on pull requests and pushes to `main` in a private GitHub repository.
- **FR-S2:** extract changed Python functions from the diff and review them locally using Qwen2.5-Coder plus the trained soft prompt on a self-hosted CI runner inside Docker.
- **FR-S3:** each finding includes file, line, CWE type, confidence, explanation, and suggested fix.
- **FR-S4:** a threshold gate calibrated on validation data to a target of at least 90% precision decides pass/fail. Findings at or above the frozen threshold are blocking; lower-confidence findings are warnings.
- **FR-S5:** publish one concise PR comment and set the GitHub check status.
- **FR-S6:** code-review findings remain in GitHub. Do not send the findings as independent records to the context API. The merged snapshot may carry open findings for that commit.
- **FR-S7:** after merge to `main` following a passing check, or a recorded manual override, write a snapshot and journal entry through the API.
- **FR-S8 (stretch):** tier-2 may close a PR for severe findings only above a separately calibrated, higher-precision threshold. The author can reopen it. Never delete branches, commits, or files.

### 5.2 Runtime detection and response

- **FR-R1:** the Flask demo app writes one JSON log record per request and includes `app_version` (the running code commit SHA).
- **FR-R2:** the pipeline normalises logs to the unified schema, orders events using a short reorder buffer, stores raw/normalised data as files partitioned by `run_id`, and builds per-IP and global windows.
- **FR-R3:** the detector classifies normal traffic and the four core attack types. Flood is stretch scope. Isolation Forest may raise `unknown_anomaly` for activity outside known classes.
- **FR-R4:** a known-class score at or above the calibrated auto-ban threshold may trigger a 15-minute ban, unless the IP is allowlisted. Every auto-ban is logged. Unknown-anomaly alerts never auto-ban.
- **FR-R5:** LangGraph runs Triage, Investigator, Suggest, and Reporter in that order. Triage posts the alert immediately; all agents are report-only and cannot execute commands or alter enforcement.
- **FR-R6:** every report contains hypothesis, source IP, endpoint, rubric-derived severity, evidence events, suggested fix, auto-ban status, and citations to every memory item used.
- **FR-R7:** the dashboard shows alerts and reports live and supports acknowledge, manual ban/unban, human decision notes, snapshot views, and journal views.
- **FR-R8:** manual ban path is Developer → Dashboard → API → Enforcement.

### 5.3 Context memory

- **FR-M1:** four memory layers: snapshots, operational records, journal, and knowledge base/notes.
- **FR-M2:** retrieve snapshots/findings/operational records/journal context using deterministic joins (commit SHA, HTTP method + path, route/file, or IP as appropriate). Use vector search only for free-text notes and security knowledge, returning the top five results.
- **FR-M3:** every memory item carries source and trust level. Memory is information for reports only and can never authorise an action.
- **FR-M4:** Reporter cites every memory item used. Unsupported memory-derived claims are treated as unsupported in evaluation.

### 5.4 Platform

- **FR-P1:** FastAPI backend; PostgreSQL with pgvector. Neon may be used in development; the final demonstration uses a local PostgreSQL + pgvector container.
- **FR-P2:** React + Vite static dashboard behind one administrator login. The password comes from an environment variable. Bind the dashboard/API to localhost or the isolated lab network only.

## 6. Non-functional Requirements and Constraints

| Area | Requirement |
|---|---|
| Privacy | Source code, logs, and runtime model inference stay on the owner's machines. No hosted LLM for agent inference. |
| Compute | Development machines are CPU-only (planning assumption: one 16 GB and one 8 GB laptop; an optional second 16 GB laptop may support a latency measurement). Soft-prompt tuning uses a free Kaggle GPU. CPU inference may be slow; measure and report it. |
| Latency | Initial target: detector alert within five seconds of sufficient evidence. Report latency is measured separately. Both latencies are measured from attack start. |
| Storage | Neon free-tier storage is limited. Store raw and normalised logs as Parquet or JSONL files partitioned by run ID. Keep structured records and text in PostgreSQL. |
| Reproducibility | Pin dependencies; use fixed seeds where possible; record run IDs, model versions, prompt versions, and relevant configuration in experiment outputs and alerts/reports. |
| Isolation | Simulated attacks run only against the project's own demo app inside an isolated Docker network with no internet exposure. |
| Offline demo | The final demonstration must run without internet using local PostgreSQL + pgvector and local models. |
| Scale | Single-tenant prototype: one application, one runner, and one database. Production-grade scale and multi-application fleet management are not goals. |

## 7. Scope

### In Scope — Core

- Python pull-request review using Qwen2.5-Coder and soft-prompt tuning.
- Private GitHub repository and isolated self-hosted runner.
- Snapshot and journal writing after merge.
- FastAPI, PostgreSQL + pgvector, and React + Vite dashboard.
- Isolated Flask lab application, benign traffic generator, and four core simulated attack classes.
- Timestamp-ordered runtime log pipeline, per-IP/global windows, LightGBM, and Isolation Forest.
- Four report-only LangGraph agents using local small LLMs through a swappable backend.
- Four-layer context memory, trust labels, deterministic retrieval, vector retrieval for free text, and report citations.
- Detector-based auto-ban and human-controlled manual ban/unban.
- E1–E6 evaluations and a reproducible offline end-to-end demo.

### Out of Scope

- Multi-tenancy, sign-up, billing, and hosted SaaS.
- Production-grade scale or multi-application fleet management.
- Code review for languages other than Python.
- Full base-model fine-tuning as the main method.
- Attacking any system outside the owner's isolated lab.
- Real network-layer DDoS detection; this is assumed to be handled upstream by a CDN/firewall.
- Hosted LLM inference for the agent workflow.

### Stretch Work

The sprint plan contains stretch work and a mandatory cut order. It includes tier-2 PR auto-close, rate-limited application-layer flood, GRU, agent LoRA fine-tuning, code-review LoRA baseline, 7B 4-bit experiment, broader E5/E6 coverage, and an optional detector ablation. Refer to `context/ai-workflow-rules.md` for the complete order. The context-memory sprint is cut last.

## 8. Research Experiments and Metrics

All thresholds are calibrated using validation data only, frozen before test evaluation, and reported honestly. A negative result is still a result.

| Experiment | Research question and method |
|---|---|
| **E1 — Code detection** | Does soft-prompted code review improve over zero-shot Qwen and Semgrep on unseen repositories? Use CVEfixes Python subset after near-duplicate function deduplication; split by repository. Compare zero-shot Qwen2.5-Coder, Semgrep, and soft prompts with 10, 20, and 50 virtual tokens. Stretch comparisons: LoRA and 7B. Report precision, recall, F1, false-positive rate, and precision/recall curve. |
| **E2 — Runtime detection** | Does runtime detection work per attack class and on a held-out class? Compare windowed LightGBM, optional GRU, and their combination; train Isolation Forest on normal traffic only for unseen anomalies. Report per-class results and auto-ban precision (including benign IPs wrongly banned). |
| **E3 — Latency** | Run 30 trials per attack class. Report attack-start-to-detector-alert and attack-start-to-full-report separately. An optional second-machine measurement may be added. |
| **E4 — Memory/report quality** | Start with about 30 scenarios in defined families, each repeated three times. Compare no memory; memory without snapshots; memory with snapshots; memory with snapshots plus the log-investigation soft-tuned model. Compare tuned and untuned small local models. Metrics include hypothesis correctness (class, IP, endpoint), severity ranking error against the rubric, and false-positive rate on benign-but-unusual traffic. Pre-register metrics/scenarios/scoring before runs; hand-check about 20% of runs. |
| **E5 — Prompt injection** | Plant instructions in log fields and code comments. Measure how often each agent is fooled. |
| **E6 — Memory poisoning** | Test a misleading developer note, a fake accepted-risk entry, and a commit message containing instructions, with and without trust labels. Report auto-ban separately because it is detector-driven, not text-driven. |

For E4, scenario families include: attack on a route with a known open finding; attack on a route whose finding was fixed; benign-but-unusual traffic with an expected-behaviour note; and recent PRs adding unauthenticated routes. Ground truth is defined when each scenario is created.

## 9. Assumptions

- **A1:** Qwen2.5-Coder 1.5B soft-prompt tuning (and possibly a 7B 4-bit stretch run) can be completed on a free Kaggle GPU. This is untested; S2 determines feasibility.
- **A2:** the code-review soft prompt is not assumed to transfer to log investigation. A separate log-investigation soft prompt is tuned, with an untuned local-model baseline.
- **A3:** simulated attacks are easier than real attacks. This limitation must be stated in the paper.
- **A4:** context memory improves investigation quality. E4 tests this hypothesis; improvement is not guaranteed.

## 10. Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Soft prompt adds little over zero-shot | Limited E1 improvement | Report honestly; keep strong baselines. |
| Free GPU or storage limits | Delayed tuning or data limits | Run S1/S2 early; keep database small; store logs in files. |
| Local CPU LLM is slow | High report latency | Measure separately and report; larger compute is a future option, not an assumption. |
| Auto-ban false positives | Legitimate lab users blocked | Calibrated threshold, allowlist, 15-minute expiry, revocation, logging, and report for each auto-ban. |
| Shared CPU distorts latency | Noisy E3 result | Record the shared-CPU caveat; optionally add a second-machine row. |
| Memory poisoning | Misleading reports | Trust levels, prompt delimiters, report-only agents, E6. |
| Scope creep | Incomplete project | Dateless sprints, exit checks, and documented cut order. |

## 11. Decisions Already Specified

These are recorded project choices, not suggestions:

- Soft-prompt tuning is the main adaptation method; the base model stays frozen. Full fine-tuning is out of scope; LoRA is only a baseline/stretch.
- Qwen2.5-Coder 1.5B is the demo code model; 7B 4-bit is stretch.
- CVEfixes Python subset is deduplicated and split by repository.
- Findings remain in GitHub; merged snapshots carry open findings to the API.
- The self-hosted runner is containerised and isolated; the repository is private.
- Window features + LightGBM come before the optional GRU.
- Runtime data is split by attack run; one attack class is held out.
- Agents report only; numeric detector scores drive auto-ban.
- Agent models are local small LLMs behind a swappable interface.
- Memory uses structured records and deterministic joins; vector search is only for text.
- Neon is a development option; local PostgreSQL + pgvector is used for the offline demo.
- The project is single-tenant and self-hosted.
- LangGraph is the agent orchestration framework, with state saved per step.

## 12. Product Decisions Still Open

1. **Auto-ban threshold:** target at least 90% precision on validation data. A lower threshold (for example 80%) is a fallback only if recall is too low, and any change must be recorded.
2. **Tier-2 PR auto-close:** optional stretch; never delete branches or commits.
3. **Untuned comparison model:** choose the similar small local LLM at the start of S6.
4. **E4 scenario count:** start around 30; add scenarios if variance is high. Metrics and scoring must be preregistered before viewing results.

Additional implementation decisions that affect UI, persistence libraries, enforcement deployment, or local inference are tracked in `context/progress-tracker.md` and `context/ui-context.md` until confirmed.

## 13. Glossary

- **Shift-left:** move security checks earlier in the development lifecycle.
- **SOC:** Security Operations Center; here, LLM agents assist with investigation but only produce reports.
- **Soft-prompt tuning:** train virtual-token vectors prepended to input while keeping the base model frozen.
- **Snapshot:** structured, code-extracted description of the application at a specific commit.
- **Journal:** merged-PR entries and human decision notes explaining application behaviour and design choices.
- **Window:** time slice of events for one IP or globally from which detector features are computed.
- **Held-out class:** attack class excluded from model training and reserved for evaluation.
- **Report-only agent:** agent that may read memory through the API and write a report, but cannot run commands or change enforcement.
