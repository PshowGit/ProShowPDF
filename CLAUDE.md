# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## ProShow PDF — Web-to-PDF Converter (Windows x64)

**Purpose:** Desktop application (PySide6 GUI + Playwright/Chromium headless) that converts web pages to single-page continuous PDFs with high visual fidelity.

**Version:** the only source of truth is `proshowpdf/__init__.py:__version__` (the `version` in `pyproject.toml` is stale and unused).

**Stack:** Python 3.13, PySide6 6.8.1, Playwright 1.49 (Chromium headless), asyncio, pytest, PyInstaller (onedir), openpyxl 3.1.2, xlrd 2.0.1, PyMuPDF 1.27.2.3.

---

## Quick Start

```bash
# Setup (one-time)
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium

# Run
python -m proshowpdf

# Tests (asyncio_mode=auto, testpaths=tests; no linter/type checker is configured)
pytest -q

# Build (onedir distributable)
rebuild.bat
# Or manually: pyinstaller packaging/proshowpdf.spec --noconfirm
# Output: dist\ProShowPDF\ProShowPDF.exe + ProShowPDF-Setup.exe (233 MB, Inno Setup) with bundled Chromium
```

---

## Architecture

### Three-Layer Design

1. **Core (`proshowpdf/core/`)** — Pure Python, no Qt/Playwright imports in the UI layer
   - `models.py` — Data classes (ConversionSettings, JobResult, JobStatus, JobItem with optional custom_filename)
   - `errors.py` — Typed exception hierarchy
   - `url_utils.py` — URL validation, normalization, parsing (txt/csv/xlsx/xls)
   - `naming.py` — Windows-safe filenames, collision resolution, custom filename sanitization
   - `cookie_banner.py` — Best-effort consent/overlay handling: `dismiss_cookie_banner` (known selectors + exact-text accept buttons + popup close affordances), `remove_blocking_overlays` (centre-covering modals), and `remove_floating_widgets` (chat bubbles + edge-docked widgets). See "Overlay & Consent Handling" below.
   - `page_converter.py` — Per-page conversion: navigate → clear anti-bot challenge → dismiss cookies/overlays (with navigation safety net) → scroll lazy-load → measure height → render PDF → trim trailing whitespace; supports optional custom_filename for per-URL naming
   - `pdf_postprocess.py` — Post-render PDF cleanup: rasterize the page, find the bottom of the main content block (stopping at the first large whitespace gap) and crop the page to it, removing the blank band Chromium's printToPDF leaves after the footer along with any `position: fixed` widgets baked into it (PyMuPDF)
   - `browser_pool.py` — Single Chromium instance + isolated BrowserContext per URL + viewport sizing
   - `converter_engine.py` — Batch orchestration: asyncio.Semaphore for concurrency cap, retry/backoff, progress callbacks, cancellation, supports optional custom_filenames for per-URL PDF naming

2. **Bridge (`proshowpdf/bridge/`)** — Qt ↔ Async boundary
   - `controller.py` — ConversionController(QObject): a plain `threading.Thread` hosting the asyncio event loop (not a QThread), emits Qt signals (progress, finished, failed, cancelled), accepts commands (start, cancel, shutdown)

3. **UI (`proshowpdf/ui/`)** — Pure PySide6
   - `main_window.py` — Assembles widgets, wires controller signals/slots; on batch end/failure/cancel pops a system-tray toast + taskbar flash + beep (`_notify`, degrades gracefully when no system tray)
   - `widgets/` — UrlInput (drag-drop txt/csv/xlsx/xls with optional custom filenames in column 2, real-time URL counter), OptionsPanel (settings form), ProgressView (realtime bar + status list), ResultsPanel (summary + CSV export + open-folder)
   - `theme.py` — Apply dark/light QSS stylesheets from `resources/qss/`; the saved choice lives in QSettings and defaults to **light** (`SettingsStore.load_theme`)
   - `animations.py` — fade_in helper (micro-interactions)

**Auto-update** (GitHub Releases + SHA-256 + Inno Setup; no separate updater exe). See "Auto-Update" below.
- `proshowpdf/update_checker.py` — `UpdateChecker` (QThread) polls `releases/latest` once per session; `fetch_latest_release()` returns `ReleaseInfo` incl. the `ProShowPDF-Setup.exe` asset (url, size, sha256 from GitHub's `digest`). Semver compare with prerelease handling (`is_newer`, `should_offer`). Silent on any failure.
- `proshowpdf/updater.py` — no Qt: `Updater` (`is_updatable_installation`, `prepare` = download + verify, `launch`), `download_installer`, `verify_sha256`. Extra verifiers (e.g. code signing) plug in via `Updater(verifiers=...)`.
- `proshowpdf/ui/update_flow.py` — `UpdateFlow`: dialogs, progress, deferral while a batch runs, shutdown handoff. `MainWindow` only owns an `UpdateFlow` and the `_running` flag.
**Persistence:** `proshowpdf/persistence/settings_store.py` (QSettings wrapper; also `auto_update_enabled` — default true, no UI; set it to false in `HKCU\Software\ProfessionalShow\ProShowPDF` to disable the startup check — and `skipped_version`)
**Logging:** `proshowpdf/logging_setup.py` (RotatingFileHandler to `%LOCALAPPDATA%/ProShowPDF/logs/`)

---

## Key Design Decisions

### Concurrency Model
- **One async event loop in a dedicated `threading.Thread`** (not a Qt thread pool); the browser is launched per batch inside `ConverterEngine.run`, so no Chromium process exists while idle. Single Chromium instance reused across all URLs.
- **Semaphore governs concurrency** (default 3 simultaneous conversions).
- **Cancellation is cooperative:** `task.cancel()` → `finally` blocks close pages/contexts/browser (no orphan processes).

### Fidelity (Rendering)
- `emulate_media("screen")` — on-screen appearance, not print styles.
- `print_background=True` — preserve CSS colors/gradients.
- Margin=0 — edge-to-edge PDF.
- Dynamic height: measure `scrollHeight` after `networkidle` + scroll lazy-load + `document.fonts.ready`.
- Trailing-whitespace trim: Chromium's `printToPDF` can lay a page out shorter than the measured `scrollHeight` (large image/gallery sections re-flow shorter in the PDF pass), leaving a blank band after the footer with `position: fixed` widgets baked into it. `pdf_postprocess.trim_trailing_whitespace` crops the rendered PDF to its real content bottom (best-effort; never fails the conversion).
- Single page: `page.pdf(..., page_ranges="1")` — sub-pixel rounding can spill a blank second page; that both ships an empty page and makes the output multi-page, so the (single-page-only) trim would be skipped.

### Overlay & Consent Handling (`cookie_banner.py` + `convert_page`)
Three escalating, best-effort tiers, all gated by `ConversionSettings.handle_cookie_banners`:
1. **Known selectors** (`_KNOWN_SELECTORS`) — accept buttons of common platforms (OneTrust, Cookiebot, Didomi, Amazon `#sp-cc-accept`, …) and `_CLOSE_SELECTORS` for popup/modal close affordances.
2. **Exact-text accept buttons** — `:text-is` on `button`/`[role=button]`/`input` only. **Exact, not substring, and never `<a>` links** — substring `:has-text` made "OK" match "informativa sui c**ook**ie" and links navigate to policy pages. Do NOT reintroduce `:has-text` here.
3. **Generic overlay removal** (`remove_blocking_overlays`) — strips the top-most large `position:fixed` element at the viewport centre (consent walls / region dialogs in any language) via `elementFromPoint`, then clears `overflow`/`position` scroll locks so the revealed page measures correctly.
4. **Floating-widget removal** (`remove_floating_widgets`) — hides known chat/support vendor containers (HubSpot, Intercom, …) plus, geometrically, any `position:fixed` element docked to a viewport edge that is **neither** a full-width bar (header/cookie) **nor** a full-height side panel — the signature of chat bubbles, social rails, back-to-top and floating CTAs. Run **twice** (before scrolling and again right before measuring) because these scripts mount late.

**Navigation safety net:** if a dismissal click still leaves the requested page (`_navigated_away` compares host+path, ignoring query/fragment), `convert_page` re-opens the target URL and only re-runs overlay removal (which never navigates).

`_try_click` clicks the first *visible* match (not just `.first`) so hidden duplicate buttons don't shadow the live one.

### Windows x64 Only
- `proshowpdf/__main__.py` checks architecture at startup; exits with error dialog on 32-bit systems (Playwright Chromium is x64-only).

---

## Code Conventions

- **Type hints everywhere** (PEP 484).
- **No comments except WHY** (not WHAT — well-named code explains itself).
- **Error handling:** Typed exceptions (ConversionError subclasses) with `.error_type` attribute for classification (navigation, timeout, render, output).
- **Testing:** pytest + pytest-asyncio; unit tests for core modules (url_utils, naming, page_converter); integration tested via E2E conversion.
- **Logging:** Structured log messages with context (URL, attempt number, timestamp).

---

## Common Tasks

### Add a New Conversion Setting
1. Add field to `ConversionSettings` (proshowpdf/core/models.py).
2. Expose in `OptionsPanel.load()`/`to_settings()` (proshowpdf/ui/widgets/options_panel.py).
3. Persist via `SettingsStore.load_settings()`/`save_settings()` (proshowpdf/persistence/settings_store.py).
4. Use in `convert_page()` or `ConverterEngine` (proshowpdf/core/page_converter.py or converter_engine.py).

### Add Support for a New File Format (URL Lists)
- Extend `DragDropPlainText._load_file()` and add a `_read_<format>()` method to extract URLs and optional custom filenames.
- Return `(text, custom_names_dict)` where custom_names_dict maps URL → custom_pdf_name.
- UrlInput.custom_filenames() returns a parallel list to urls() with None for URLs without custom names.
- Update dialog filter in `_import_file()` QFileDialog.

**Custom Filename Format (all file types):**
- Column 1: URL
- Column 2 (optional): Custom PDF filename (without .pdf extension)
- Header row is auto-detected and skipped if it contains "url", "name", "filename"

### Improve Cookie Banner / Overlay Heuristics
- Prefer a platform-specific entry in `_KNOWN_SELECTORS` (a real accept button id/class) over text — it runs first and is unambiguous.
- `_ACCEPT_TEXTS` are matched **exactly** (`:text-is`) on buttons only; add the full button label, not a fragment. Never switch back to substring/`:has-text` or to clicking `<a>` links (see "Overlay & Consent Handling").
- For blocking modals without a clean accept button, rely on `remove_blocking_overlays` (no edit needed) rather than adding fragile selectors.
- Test by rendering the site and checking logs for "Dismissed banner/overlay via …" / "Removed N blocking overlay(s)".

### Style UI Components
- Dark theme: `proshowpdf/resources/qss/dark.qss`
- Light theme: `proshowpdf/resources/qss/light.qss`
- Note: `-margin-left`, `-margin-right` etc. work; don't use shorthand `margin:`.

---

## Testing

```bash
# Run all tests
pytest -v

# Run specific test
pytest tests/test_url_utils.py::test_normalize_adds_scheme_and_trims -v

# Run with coverage
pytest --cov=proshowpdf tests/
```

**Test Structure:**
- `tests/test_url_utils.py` — URL validation/parsing
- `tests/test_naming.py` — Filename sanitization, collision resolution
- `tests/test_page_converter.py` — Height/dimension logic, `_navigated_away`, convert_page (AsyncMock page)
- `tests/test_cookie_banner.py` — dismissal click flow + `remove_blocking_overlays` + `remove_floating_widgets` (mock page)
- `tests/test_pdf_postprocess.py` — whitespace-trim row scan + crop (synthetic PyMuPDF PDFs)
- `tests/test_update_checker.py` — semver/prerelease compare, release + asset/digest parsing, network/JSON failures (mocked `urlopen`)
- `tests/test_updater.py` — download (progress, interrupt, cancel, size), SHA-256, untrusted URLs, launch args, `unins000.exe` rule (fake opener/launcher, no network)
- `tests/test_update_flow.py` — defer while busy, skipped version (offscreen Qt)

Note: UI/notification paths use modal `QMessageBox`/system tray; smoke-test with `QT_QPA_PLATFORM=offscreen` and avoid calling the modal slots (`_on_failed`/`_on_cancelled`) headless — they block.

---

## Known Limits & Future Work

**Known Issues:**
- Pages with aggressive anti-bot detection or login requirements may fail.
- Cookie banner heuristics don't cover 100% of consent platforms (disableable from UI).
- Very tall single-page PDFs (entire page in one image) can be I/O intensive.

**Future Enhancements:**
- Persistent browser profiles for login-requiring sites.
- Standard page-size formats (A4) as optional mode.
- Persistent job queue (resume crashed batches).
- Multi-language UI.

---

## Debugging

**Enable verbose logging:**
```python
# In app.py, change setup_logging() to:
setup_logging(level=logging.DEBUG)
```

**Browser logs:**
Playwright logs are emitted to stderr. Redirect or filter in console scripts if noisy.

**Headless Testing (offscreen rendering):**
```python
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
# ... then run your UI code
```

---

## Packaging & Distribution

**Build (automated):**
```bash
rebuild.bat
```
Recompiles the exe with PyInstaller, then builds `ProShowPDF-Setup.exe` (233 MB, fixed name — no version) with Inno Setup (`packaging/installer.iss`, per-user install, no admin). Needs Inno Setup 6: `winget install JRSoftware.InnoSetup` (`rebuild.bat` locates `ISCC.exe` via PATH or the default install dirs). The version comes from `proshowpdf/__init__.py:__version__`, read automatically by both `rebuild.bat` (passed to ISCC as `/DAppVersion`) and `deploy.bat`.

**Build (manual):**
```bash
.venv\Scripts\pyinstaller packaging\proshowpdf.spec --noconfirm
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" /DAppVersion=<version> packaging\installer.iss
```

**Bundling:** The spec resolves pinned Chromium revision from `playwright/driver/package/browsers.json` and bundles only the active browser + headless shell + ffmpeg, then uses `packaging/rthook_playwright.py` to redirect `PLAYWRIGHT_BROWSERS_PATH` at runtime.

**Distribution:** Deliver `ProShowPDF-Setup.exe` (233 MB); users run it (per-user install under `%LOCALAPPDATA%\Programs\ProShowPDF`, Start menu entry, uninstaller in Apps & features; unsigned, so SmartScreen warns once). The fixed asset name keeps a stable landing-page link: `https://github.com/PshowGit/ProShowPDF/releases/latest/download/ProShowPDF-Setup.exe` always serves the newest release. See DOWNLOAD_GUIDE.html for user instructions.

**Verifying the installer:** `powershell -NoProfile -ExecutionPolicy Bypass -File packagingerify_installer.ps1` silently installs (into a path with a space), upgrades in place (checks stale `_internal` files are removed) and uninstalls.

**Releasing:** Bump `proshowpdf/__init__.py:__version__`, then run `rebuild.bat` (builds the setup) and `deploy.bat` (creates GitHub Release `vX.Y.Z`). Both read the tag from `__version__`, so the build and the release tag can't drift — and the in-app update check compares the running `__version__` against the latest release tag. `deploy.bat` refuses to publish if that tag already exists (a reminder that `__version__` wasn't bumped). `deploy.bat` needs the GitHub CLI; it locates `gh` via PATH and falls back to `%ProgramFiles%\GitHub CLI\gh.exe`.

### Auto-Update

Flow: startup check → newer release? → dialog (Scarica aggiornamento / Ricordamelo più tardi / Salta questa versione; nothing is downloaded until the user clicks) → download to `%TEMP%\ProShowPDF\updates\<version>\` → SHA-256 vs GitHub `digest` → `MainWindow.close()` (stops controller/event loop; no Chromium exists when idle) → `ProShowPDF-Setup.exe /SILENT /NORESTART /relaunch=1` → Inno `[Run]` entry `Check: ShouldRelaunch` restarts the app in the same folder.
- Only the asset named exactly `ProShowPDF-Setup.exe` is used, with an `https://github.com/...` URL (redirects must stay HTTPS). No token, no `SHA256SUMS.txt`.
- Installs without `unins000.exe` next to the exe (old ZIP installs, dev runs) are **not** auto-updated: the dialog offers the release page instead. Same fallback when the asset or digest is missing.
- Never offered/installed while a conversion runs: `offer_pending()` is called when the batch finishes/fails/is cancelled.
- Any error (offline, rate limit, bad hash, cancel, launch failure) keeps the current version; a failed launch after shutdown relaunches the current exe.
- Settings and logs live outside the install dir and survive the upgrade; `AppId` in `installer.iss` must never change.
- Limits: the installer is **not code-signed** (SHA-256 only proves it matches what the release publishes); every update downloads the full ~234 MB; versions released before this feature (<= 1.0.3) must be updated manually once.
- Release test: publish `vX.Y.Z` with `ProShowPDF-Setup.exe`, start an older installed build and follow the dialog. Offline upgrade check (safe, uses a test AppId): `powershell -File packaging\verify_update_upgrade.ps1`. `verify_installer.ps1` refuses to run when ProShow PDF is installed (same AppId).

**Editing the `.bat` scripts (gotcha):** they must keep **CRLF** line endings — `cmd.exe` misparses `if(...)` blocks in LF files ("not was unexpected at this time"), and the Edit/Write tools write LF. `.gitattributes` enforces `*.bat eol=crlf`; if a tool rewrites a script as LF, convert it back (`read bytes → replace \r\n with \n → \n with \r\n`) before it ships. Also never put unescaped parentheses in an `echo` **inside** an `if(...)` block — the `)` closes the block early.

---

## References

- **Design Spec:** `docs/superpowers/specs/2026-06-16-proshowpdf-design.md`
- **Implementation Plan:** `docs/superpowers/plans/2026-06-16-proshowpdf.md`
- **README:** `README.md` (user-facing setup & features)
