# AI Tokens Saver

Tray app for Windows, macOS and Linux that trims Claude Code and Codex token
costs. It runs a local compression proxy between your coding agent and the
model provider, so less context is sent on every request.

This is a personal fork. Everything runs on your own machine:

- No account, sign-in, trial or paid plan. Optimization is always on and unlimited.
- No calls to the original vendor's account, pricing or telemetry API.
- New name, dark theme and icon.

## Credits

AI Tokens Saver is built on these projects:

- **[headroom-desktop](https://github.com/gglucass/headroom-desktop)** by
  Garm Tech BV (gglucass) and contributors (MIT License). AI Tokens Saver is a modified copy of
  its v0.9.69 source. The original copyright notice is kept in [LICENSE](LICENSE).
- **[headroom](https://github.com/headroomlabs-ai/headroom)** by Headroom Labs
  (Apache-2.0), the compression engine the app installs and runs.

If AI Tokens Saver saves you money, think about supporting the original authors.
The upstream README is in [docs/UPSTREAM_README.md](docs/UPSTREAM_README.md).

## What changed from upstream

| Area | Change |
|------|--------|
| `src-tauri/src/pricing.rs` | `get_pricing_status` returns a local unlimited status. The vendor HTTP client is disabled. Activation succeeds locally. The paywall-first onboarding is off. |
| `src/App.tsx` | Upgrade button, sign-in/account card, invite and upgrade views removed. |
| `src/styles.css` | New AI Tokens Saver design system: dark slate surfaces, emerald accent, IBM Plex Sans / JetBrains Mono stacks. |
| Branding | Name, window titles, tray menu, app icon, installer art (`branding/make_icon.py`). |
| CI | One workflow, `build-windows.yml`, that builds an unsigned NSIS installer. |

App data still lives in `%LOCALAPPDATA%\Headroom` (or the platform equivalent),
so an existing runtime is reused. Do not run AI Tokens Saver and the original app at
the same time: they share ports and data.

## Build

Requirements: Node 22+, Rust stable, and on Windows the MSVC build tools.

```bash
npm ci
npx tauri build --bundles nsis
```

The installer is written to `src-tauri/target/release/bundle/nsis/`. Pushing a
`v*` tag makes CI publish it as a GitHub release.

Builds are unsigned, so Windows SmartScreen will warn on first run.
