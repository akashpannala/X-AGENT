# CyberGuardian — UI Context

## 1. Status and Product Surface

The dashboard framework and operator capabilities are specified. The component library and language are confirmed by the owner; the final visual design is **not** fully specified. Do not invent a palette, typography, icon set, or responsive layout and present it as an approved decision.

Confirmed decisions:

- **Component library:** Astryx (Meta design system, MIT, currently in beta), pinned at 0.7.23 and built on React 19 and StyleX.
- **Frontend language:** TypeScript.
- **Placeholder theme:** the Astryx neutral theme. The final visual theme, palette, typography, icon set, radius, spacing, and responsive targets remain open.

- **Frontend:** React 19 + Vite + TypeScript static build.
- **Authentication:** one administrator login; no registration, OAuth, or multi-user administration.
- **Network exposure:** localhost or isolated lab network only.
- **Backend:** FastAPI.
- **API communication:** REST plus Server-Sent Events at `GET /stream` for live dashboard updates, as specified in the API design.

## 2. Required Dashboard Areas

The dashboard must support the following functional areas:

1. **Authentication:** single administrator login.
2. **Alerts:** live alert list ordered by severity then time. Display time, source IP, predicted class, confidence, auto-ban status, and report status.
3. **Report detail:** hypothesis, severity and its rubric inputs, evidence events, suggested fix, auto-ban status, and memory citations. Citations must be traceable to the source memory item, layer, and trust level. Actions: acknowledge, ban IP, unban.
4. **Bans:** active and historical bans, source (automatic or manual), reason, expiry, and revoke control.
5. **Snapshots:** snapshots by commit, open findings included in the snapshot, and diffs against the previous snapshot. Diffs include new/removed routes, authentication changes, dependency changes, input changes, and findings opened/closed where available.
6. **Journal:** merged-PR entries, human decision notes, and monthly overview. Allow a human note with author, trust level, and linked route/file.
7. **Settings:** allowlist management.

Do not add public sign-up, OAuth, billing, multi-tenant administration, or hosted-SaaS screens.

## 3. Functional Flow and Action Authority

- A detector alert is displayed as soon as Triage posts it; the report may still be investigating.
- A report may be marked incomplete if an agent/LLM times out or fails.
- The developer can acknowledge an alert/report or initiate a manual ban/unban through Dashboard → FastAPI → Enforcement.
- Automatic bans are initiated by the ML detector only, from its calibrated numeric score. Display the auto-ban status and expiry separately from human-triggered manual actions.
- LLM suggestions are explanatory report content, not executable controls. Never render an LLM suggestion as an action that executes automatically.
- Severity is used for display and ordering; it does not trigger enforcement.
- Allowlisted IPs must be protected from auto-ban.

## 4. Data Presentation and Trust

- Treat logs, URLs, queries, user agents, form values, PR titles, commit messages, code comments, developer text, and retrieved memory text as untrusted display data.
- Render untrusted values as escaped text, never as executable markup or HTML.
- Display memory citations with source ID, layer, and trust level (T0–T3). Distinguish code/system-extracted facts, human notes, LLM-derived summaries, and raw untrusted text.
- Do not imply that memory proves a claim when no relevant memory was found. The report should explicitly state when memory is unavailable or empty.
- Do not expose service tokens, admin passwords, or other secrets in the browser bundle, logs, or UI.
- Show active, expired, and revoked ban states only when supported by returned backend data.

## 5. UI States to Support

- Login form, authentication failure, and session expiry where applicable.
- Loading, empty, and error states for alerts, reports, snapshots, journal, bans, and allowlist.
- Alert visible while its report is pending/in progress.
- Report complete versus incomplete after agent failure/timeout.
- Memory unavailable versus memory lookup completed with no matches.
- Active, expired, and revoked ban states.
- Auto-ban versus manual ban origin.
- API/SSE connection loss and recovery states. Exact reconnection behaviour must be confirmed during implementation if not already specified by the existing repository.

Exact copy, visual treatment, and component interactions for these states remain UI design decisions.

## 6. Theme, Colour Tokens, and Visual Language

**Decision pending.** The Astryx neutral theme is the S0 placeholder. The final visual theme, dark or light direction, colour palette, and visual reference are not approved. Do not assume a dark SOC console or any other direction.

Semantic CSS roles are listed below as proposed token names only. Their values are not approved and must remain unset/TBD until the owner confirms a visual system.

| Role | CSS variable | Value |
|---|---|---|
| Page background | `--bg-base` | TBD |
| Surface | `--bg-surface` | TBD |
| Elevated surface | `--bg-elevated` | TBD |
| Primary text | `--text-primary` | TBD |
| Secondary text | `--text-secondary` | TBD |
| Muted text | `--text-muted` | TBD |
| Primary accent | `--accent-primary` | TBD |
| Border | `--border-default` | TBD |
| Error | `--state-error` | TBD |
| Warning | `--state-warning` | TBD |
| Success | `--state-success` | TBD |

## 7. Typography, Radius, Spacing, and Components

All choices remain **TBD**:

| Area | Current status |
|---|---|
| UI font family and type scale | Not specified. |
| Monospace font for paths, IDs, code, and technical values | Not specified. |
| Border-radius scale | Not specified. |
| Spacing/density scale | Not specified. |
| Shadows/elevation | Not specified. |
| Component library | Astryx 0.7.23 is confirmed. Do not add another component library without approval. |
| Styling system | Astryx ships prebuilt CSS; the placeholder uses plain CSS for layout. Any additional styling framework needs approval. |
| Icon library | Astryx theme icons; a separate icon set is not specified. |
| Frontend language | React 19 with TypeScript is confirmed. |
| Responsive targets | Desktop/tablet/mobile support is not specified. |

Do not add dependencies or generate a visual component system until the relevant choices are approved. Existing repository conventions should be inspected before proposing replacements.

## 8. Information Architecture and Layout

The functional areas above are specified, but page placement, navigation model, sidebar/topbar, page composition, table/card patterns, responsive breakpoints, and modal patterns are not. Do not treat wireframe examples in technical notes as a final visual design. Before detailed UI implementation, confirm:

1. Dark-only, light-only, or both.
2. Visual direction/reference (e.g. restrained SOC console or neutral admin workspace).
3. JavaScript or TypeScript.
4. Styling approach and component library, if any.
5. Fonts and icon set.
6. Responsive targets.

Until confirmed, implementation may establish data contracts, API integration, and a basic functional structure consistent with the existing repository, but must not lock in an unapproved final visual system.
