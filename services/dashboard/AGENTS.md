# Dashboard — Astryx and TypeScript conventions

This area is the CyberGuardian dashboard: React 19, Vite, and TypeScript, built with the Astryx design system.

## Stack

- React 19, Vite, and TypeScript.
- Astryx pinned at 0.7.23: `@astryxdesign/core`, `@astryxdesign/theme-neutral`, and the `@stylexjs/stylex` peer.
- The neutral theme is a placeholder. Do not treat it as the final approved visual theme.

## Conventions

- Import each Astryx component from its subpath, for example `@astryxdesign/core/Button`, `@astryxdesign/core/Stack`, `@astryxdesign/core/Heading`, `@astryxdesign/core/Text`, `@astryxdesign/core/Card`, and `@astryxdesign/core/Badge`.
- Wrap the app in `Theme` from `@astryxdesign/core/theme` with `neutralTheme` from `@astryxdesign/theme-neutral/built`.
- Import the CSS in `src/main.tsx`: `@astryxdesign/core/reset.css`, `@astryxdesign/core/astryx.css`, `@astryxdesign/theme-neutral/theme.css`, and `@astryxdesign/theme-neutral/fonts.css`.
- Keep dependencies pinned. Astryx is beta on a 0.x line, so read the installed type definitions before using a new prop.
- Do not run `npx @astryxdesign/cli init` against the root `AGENTS.md`. This file is the area guide; keep it current instead.

## Commands

- `npm install`
- `npm run build`
- `npm run dev`

The dev server proxies `/api` to `http://localhost:18000`. In the compose stack, nginx proxies `/api` to the api service.
