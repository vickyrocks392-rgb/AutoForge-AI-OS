# PHASE 21: MAC DESKTOP ARCHITECTURE
## Objective B — Native macOS Desktop Application & Process Supervision

**Date:** November 28, 2026  
**Target Host:** Mac mini M6 (24 GB RAM, Apple Silicon, macOS)  
**Freeze Alignment:** Aligned to `PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md` (Gate 0.1 — Single Source of Truth)

---

## 1. Frozen Inference Topology (Unchanged)

- **Hardware:** Mac mini M6, 24 GB unified memory, Metal GPU.
- **Runtime:** MLX / MLX-LM (`mlx==0.32.2`, `mlx-lm==0.31.3`, `mlx-metal==0.32.2`).
- **Model:** `mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2`.
- **Endpoint:** `http://127.0.0.1:19801/v1`.
- **Forbidden:** No Ollama, no cloud fallback, no unauthorized secondary inference nodes.

---

## 2. Desktop Shell Selection & Packaging Spike

- **Preferred Shell:** **Native macOS WebKit Shell via `PyWebView` (Cocoa/`WKWebView`)** packaged as `AutoForge AI OS.app`.
- **Mandatory Gate M7a Packaging Spike:** Validate **relocatable `.venv` + lightweight launcher** vs. `PyInstaller --onedir` against live `mlx`/`mlx-metal` on macOS arm64 and pin exact versions in `requirements.lock` before M7b/M8.
- **Headless Fallback:** Local-only `uvicorn` supervisor + default browser window when invoked with `--headless`.

---

## 3. Process Supervision & Attach-Only MLX Lifecycle

`DesktopSupervisor` (`apps/desktop/supervisor.py`) enforces **ATTACH-ONLY** MLX supervision (Decision D) and cooperative shutdown (Decision C):

1. Acquire single-instance lock (`~/Library/Application Support/AutoForge/run/desktop.lock`).
2. Check crash-loop marker (3 unclean exits in 60s -> offer/enter `--safe-mode`).
3. Generate ephemeral `AUTOFORGE_API_KEY = secrets.token_urlsafe(32)`.
4. **Attach-Only MLX Check (`GET http://127.0.0.1:19801/v1/models`, timeout 3s):**
   - HTTP 200 & contains `mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2` -> **Attach** (`owned_mlx=False`).
   - Unreachable -> Report `"MLX Inference Service Unavailable"` (never spawn).
   - Wrong model / unresponsive -> **Fail closed** with actionable error (never kill foreign PID).
5. Spawn `uvicorn` (`127.0.0.1:<ephemeral_port>`) with `AUTOFORGE_DATA_DIR` and `AUTOFORGE_API_KEY`; poll `/api/system/status` (15s timeout).
6. Open `WKWebView` (`http://127.0.0.1:<port>/`); inject token once via `window.evaluate_js()` into closure-scoped JS memory.
7. **Graceful Shutdown (`Cmd+Q` / `SIGTERM`):**
   - Prompt user if executions are active (`"Cancel active execution and quit?"`).
   - Stop child apps (`ApplicationRuntimeManager.stop_all()`, process-group `SIGTERM` -> 3s -> `SIGKILL`).
   - Trigger cooperative `CancellationToken` on active runs (bounded wait -> checkpoint).
   - Drain `JournalWriterThread` (`3s` timeout) and terminate owned `uvicorn` (`SIGTERM` -> 5s -> `SIGKILL`).
   - **Never** terminate the external attached MLX server.

---

## 4. Persistent Data, Configuration, and Logging Layout

All mutable data lives under `AUTOFORGE_DATA_DIR=~/Library/Application Support/AutoForge/` (`.autoforge/runtime_state.db`, `.autoforge/ui_events.db`, `.autoforge/checkpoints/`, `artifacts/`, `builds/`, `dist/`, `autoforge_learning_state/`, `config.json`, `run/`, `backups/`) and `~/Library/Logs/AutoForge/{desktop,api}.log` (10 MB × 5 rotations, key + regex secret-redacted).

---

## 5. Packaging, Installation & Upgrades

- Built via `scripts/build_mac_desktop.py` into `AutoForge AI OS.app` + `dist/AutoForge-AI-OS-macOS-arm64.dmg` with ad-hoc `codesign --force --deep --sign -`.
- Launches cleanly from Finder/Dock outside the repository directory; replacing `.app` preserves `~/Library/Application Support/AutoForge/` and runs idempotent migrations after pre-migration backup.

---

## 6. WKWebView & Local Security Boundaries

Per `PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md` Section 10:

- **Strict CSP:** `default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self' http://127.0.0.1:<port>; font-src 'self'; frame-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'`.
- **WKNavigationDelegate Lock:** Top-level navigation and redirects restricted to `http://127.0.0.1:<port>/*`; `file://`, `javascript:`, `data:` blocked; external links open via `NSWorkspace`; popups denied; downloads restricted to explicit `/api/artifacts/*/download`.
- **Token & Content Safety:** Closure-scoped JS token (never `localStorage`/`window.*`/DOM/URLs), `Host`/`Origin` validation, zero unrestricted `innerHTML`, `<iframe sandbox="" srcdoc="...">` for HTML preview (no `/api/artifacts/*/preview` endpoint), and user-initiated artifact execution only.
