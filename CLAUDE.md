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
pip install -e ".[dev]"   # pytest, pytest-asyncio, pyinstaller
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

1. **Core (`proshowpdf/core/`)** — Conversion logic (Playwright async, PyMuPDF); never imports Qt
   - `models.py` — Data classes (ConversionSettings, JobResult, JobStatus, JobItem with optional custom_filename)
   - `errors.py` — Typed exception hierarchy
   - `url_utils.py` — URL validation, normalization, parsing (txt/csv/xlsx/xls)
   - `naming.py` — Windows-safe filenames, collision resolution, custom filename sanitization
   - `cookie_banner.py` — Best-effort consent/overlay handling: `dismiss_cookie_banner` (known selectors + exact-text accept buttons + popup close affordances), `remove_blocking_overlays` (centre-covering modals), and `remove_floating_widgets` (chat bubbles + edge-docked widgets). See "Overlay & Consent Handling" below.
   - `page_converter.py` — `convert_page` pipeline, see "Conversion Pipeline" below
   - `page_layout.py` — lazy-load scrolling (`scroll_through`), image wait, `freeze_layout` (keeps screen layout when the paper is as tall as the page)
   - `expander.py` — opens tabs, accordions, `<details>`, truncated text and inner scroll boxes
   - `product_filter.py` — "Solo prodotto": recognises a product page and hides everything else
   - `images.py` — collects, downloads and appends page/gallery images
   - `sites/` — per-site rules (`amazon.py`); keep site knowledge out of the generic modules
   - `session_store.py` / `login_session.py` / `login_detection.py` — manual login, DPAPI-encrypted session state, login-wall and stale-session detection
   - `dom_scripts.py` — shared in-page JS; `report.py` — `PageReport` (warnings and image counts)
   - `pdf_postprocess.py` — `finalize_pdf`: stack spill pages, crop trailing blank space (never at a gap between blocks), shrink as vector above 14,400pt, keep links (PyMuPDF)
   - `browser_pool.py` — Single Chromium instance + isolated BrowserContext per URL (locale, colour scheme, DPR, saved session). Always headless; only the login window is visible, with the GPU disabled (an old graphics driver is suspected of freezing a PC)
   - `converter_engine.py` — Batch orchestration: asyncio.Semaphore for concurrency cap, retry/backoff (skipped for non-retryable errors), per-URL session state, progress callbacks, cancellation

2. **Bridge (`proshowpdf/bridge/`)** — Qt ↔ Async boundary
   - `controller.py` — ConversionController(QObject): a plain `threading.Thread` hosting the asyncio event loop (not a QThread), emits Qt signals (progress, finished, failed, cancelled), accepts commands (start, cancel, start/confirm/cancel_login, shutdown)

3. **UI (`proshowpdf/ui/`)** — Pure PySide6
   - `theme.py` holds the only definition of the colours and radius; `light.qss` uses `__NAME__` placeholders for them, without `margin:` shorthand. There is one theme, light: `apply_theme` also sets the Fusion style and a light palette so that Windows dark mode does not leak into unstyled parts
   - `icons.py` draws the line SVGs in `resources/icons` in any colour (needs `QtSvg`)
   - `main_window.py` — Toolbar, the two columns (`widgets/columns.py` stacks them below 960px) and results in a scroll area, action bar and status bar fixed below. "Accedi al sito" opens `login_dialog.py`; `user_environment.py` copies the Windows locale/theme/DPR into the settings; on batch end/failure/cancel pops a system-tray toast + taskbar flash + beep (`_notify`, degrades gracefully when no system tray)
   - `widgets/` — UrlInput (drag-drop txt/csv/xlsx/xls with optional custom filenames in column 2, live counter), OptionsPanel (grouped toggles, folding advanced fields), ProgressView (one table row per URL; the controller reports no phases, so running rows show an indeterminate bar, and it reports nothing on cancel, so the view marks unfinished rows), ResultsPanel (status bar, counters, CSV export), Toolbar (icon-only when the labels do not fit)

**Auto-update** (GitHub Releases + SHA-256 + Inno Setup; no separate updater exe). See "Auto-Update" below.
- `proshowpdf/update_checker.py` — `UpdateChecker` (QThread) polls `releases/latest` once per session; `fetch_latest_release()` returns `ReleaseInfo` incl. the `ProShowPDF-Setup.exe` asset (url, size, sha256 from GitHub's `digest`). Semver compare with prerelease handling (`is_newer`, `should_offer`). Silent on any failure.
- `proshowpdf/updater.py` — no Qt: `Updater` (`is_updatable_installation`, `prepare` = download + verify, `launch`), `download_installer`, `verify_sha256`. Extra verifiers (e.g. code signing) plug in via `Updater(verifiers=...)`.
- `proshowpdf/ui/update_flow.py` — `UpdateFlow`: dialogs, progress, deferral while a batch runs, shutdown handoff. `MainWindow` only owns an `UpdateFlow` and the `_running` flag.
**Persistence:** `proshowpdf/persistence/settings_store.py` (QSettings wrapper; also `auto_update_enabled` — default true, no UI; set it to false in `HKCU\Software\ProfessionalShow\ProShowPDF` to disable the startup check — and `skipped_version`)
**Logging:** `proshowpdf/logging_setup.py` (RotatingFileHandler to `%LOCALAPPDATA%/ProShowPDF/logs/`; `RedactSecrets` masks token-like URL parameters)

---

## Key Design Decisions

### Concurrency Model
- **One async event loop in a dedicated `threading.Thread`** (not a Qt thread pool); the browser is launched per batch inside `ConverterEngine.run`, so no Chromium process exists while idle. Single Chromium instance reused across all URLs.
- **Semaphore governs concurrency** (default 3 simultaneous conversions).
- **Cancellation is cooperative:** `task.cancel()` → `finally` blocks close pages/contexts/browser (no orphan processes).

### Conversion Pipeline (`convert_page`)
load (anti-bot wait, login-wall check) → cookie/overlays → widgets → lazy-load scroll → expand → product filter → lazy-load again → widgets → collect image URLs → freeze layout → measure → `page.pdf` → `finalize_pdf` → download and append images. Image URLs are gathered before printing because printing re-lays the page out. Anything imperfect goes to `PageReport.warnings` (shown in the UI and the CSV); never drop content silently.

### Fidelity (Rendering)
- `emulate_media("screen")`, `print_background=True`, margin 0, `scale=1.0`; output stays vector with selectable text.
- The paper is as tall as the page, which would resolve `vh` against it: `freeze_layout` rewrites viewport units to the on-screen pixels (including cross-origin stylesheets, hence `bypass_csp=True`), finishes animations and pins `fixed`/`sticky` elements where they appear on screen.
- `finalize_pdf` crops only the blank space after the last painted row or text block. Do not reintroduce a "stop at the first large gap" rule: it cut real content.
- PDF readers stop at 14,400pt: taller pages are scaled down as a whole, with a warning.
- **No automation masking** (no UA spoofing, stealth script or anti-detection launch args). A CAPTCHA or block is never bypassed: the job fails with `BlockedError`.

### Expansion and product filter
- `expander.py` reveals without clicking when it can. Its clicks must never follow a link, submit a form, buy, add to a cart or wishlist, pick a variant, or open menus, filters, login or chat; popup openers are not clicked, and anything that newly floats after a click is hidden; a route guard backs this up, and if a click still leaves the page it is reloaded and expanded with `clicks=False`.
- `product_filter.py` acts only when the page is clearly one product; otherwise the whole page is converted with a warning. When in doubt about a section, keep it.

### Login sessions
- The login window uses a temporary profile, deleted after export; never read the user's own browser profile and never store passwords.
- State = cookies + localStorage (Playwright 1.49 exports no IndexedDB or sessionStorage), encrypted with Windows DPAPI in `%LOCALAPPDATA%\ProShowPDF\sessions`.
- Login wall → `LoginRequiredError`, no PDF, no retry. Page visible but signed out with a saved session → PDF plus warning.

### Attached images
One page per image after the content, never upscaled. On a product page only the main product's gallery is attached (Amazon: the `colorImages` list of the selected variant, else the image thumbnails; elsewhere: the gallery box around the main picture), and nothing, with a warning, if none is recognised. Other pages take their content images. Minimum side 200px and area 60,000px², aspect at most 5:1, duplicates removed by URL and by thumbnail comparison, at most 150 images.

On Amazon, product videos are not printed as players: each gets a final page with its preview and a link (the MP4 itself, else the product page). Full-size pictures come from the large image of the viewer, never from a thumbnail's file name.

### Overlay & Consent Handling (`cookie_banner.py` + `convert_page`)
Tiers 1–3 are gated by `ConversionSettings.handle_cookie_banners`, tier 4 by the independent `remove_widgets`:
1. **Known selectors** (`_KNOWN_SELECTORS`) — accept buttons of common platforms (OneTrust, Cookiebot, Didomi, Amazon `#sp-cc-accept`, …) and `_CLOSE_SELECTORS` for popup/modal close affordances.
2. **Exact-text accept buttons** — `get_by_role("button", name=^text$)`, which also covers `<a role="button">`. **Exact, not substring, and never plain links** — substring `:has-text` made "OK" match "informativa sui c**ook**ie" and links navigate to policy pages. Do NOT reintroduce `:has-text` here.
3. **Generic overlay removal** (`remove_blocking_overlays`) — strips the top-most large `position:fixed` element at the viewport centre (consent walls / region dialogs in any language) via `elementFromPoint`, then clears `overflow`/`position` scroll locks so the revealed page measures correctly.
4. **Floating-widget removal** (`remove_floating_widgets`) — hides known chat/support vendor containers (HubSpot, Intercom, …) plus, geometrically, any `position:fixed` element docked to a viewport edge that is **neither** a full-width bar (header/cookie) **nor** a full-height side panel — the signature of chat bubbles, social rails, back-to-top and floating CTAs. Run **twice** (after overlays and again right before measuring) because these scripts mount late.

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

For a checkbox, add it to `OptionsPanel.TOGGLES` and `SettingsStore._FLAGS`.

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
- `_ACCEPT_TEXTS` are matched **exactly** on the button role only; add the full button label, not a fragment. Never switch back to substring/`:has-text` or to clicking `<a>` links (see "Overlay & Consent Handling").
- For blocking modals without a clean accept button, rely on `remove_blocking_overlays` (no edit needed) rather than adding fragile selectors.
- Test by rendering the site and checking logs for "Dismissed banner/overlay via …" / "Removed N blocking overlay(s)".

### Style UI Components
- Stylesheet: `proshowpdf/resources/qss/light.qss`
- Note: `-margin-left`, `-margin-right` etc. work; don't use shorthand `margin:`.

---

## Testing

```bash
# Run all tests
pytest -v

# Run specific test
pytest tests/test_url_utils.py::test_normalize_adds_scheme_and_trims -v

# Run with coverage
pip install pytest-cov   # not in the dev extras
pytest --cov=proshowpdf tests/
```

**Test Structure:** one `tests/test_<area>.py` per area. Browser tests use a local HTTP server (`site` fixture in `tests/conftest.py`) and real headless Chromium, never real sites; `tests/helpers.py:convert()` runs a whole conversion with expansion and product filter off unless asked. The update tests use fake openers and launchers, the UI tests offscreen Qt.

Note: UI/notification paths use modal `QMessageBox`/system tray; smoke-test with `QT_QPA_PLATFORM=offscreen` and avoid calling the modal slots (`_on_failed`/`_on_cancelled`) headless — they block.

---

## Known Limits & Future Work

**Known Issues:**
- Anti-bot protected sites fail with a clear error (nothing is bypassed, and there is no visible conversion window to solve a CAPTCHA in).
- The Amazon rules (`sites/amazon.py`) were written without a live or saved copy of the page: verify them.
- Cookie banner, expansion and product heuristics can err on unusual markup.
- IndexedDB and sessionStorage are not saved with a login; some providers (Google) refuse automated browsers.
- Very tall pages are slow and come out scaled down. At most 150 images are attached.

**Future Enhancements:**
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

**Verifying the installer:** `powershell -NoProfile -ExecutionPolicy Bypass -File packaging\verify_installer.ps1` silently installs (into a path with a space), upgrades in place (checks stale `_internal` files are removed) and uninstalls.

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
