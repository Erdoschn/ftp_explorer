# Architecture and presentation extensions

## Layer boundaries

- `ftp_client.py` owns FTP/FTPS protocol behavior, connection mode, directory listing, and file transfer. It must not import Tkinter or presentation modules.
- `preferences.py` owns local user preferences. It has no Tkinter or FTP dependencies and writes settings atomically.
- `update_checker.py` owns release discovery and verified update installation. It does not own UI layout or theme decisions.
- `app.py` coordinates user actions, background tasks, and the view. It may call application services but should not contain FTP protocol implementation or visual token definitions.
- `presentation/` owns visual styling and theme extension loading. Theme packs must not import FTP, update, or preference services.

## Theme-pack contract

A theme pack is a Python package under `ftp_explorer.presentation.themes.<theme_id>` with a `theme.py` module exporting `ThemePack`.

The pack implements:

- `apply(root)`: configure visual tokens and Tk themed-widget styles.
- `configure_tree(tree)`: apply theme-specific row and selection presentation to the file list.
- `palette`: expose semantic color tokens used by the presentation layer for non-ttk widgets.

The built-in `minimal` pack is the default. Optional packs can be registered with `register_theme(theme_id, factory)` or discovered by package name. Theme identifiers are lowercase package-safe names. Invalid or unavailable themes fall back to `minimal`.

Keep color values, fonts, row heights, spacing-related style values, and widget style definitions inside the theme package. Do not add theme-specific conditions to FTP services or transfer logic.

## Transfer mode

The local preference `passive_mode` defaults to `true`. The Settings dialog exposes Passive and Active modes. The selected value is passed into `FTPClient`; changing it while connected updates the existing session's data-connection mode before the next operation. This setting does not change FTPS encryption policy.


## Threading and UI ownership

- Tk widgets and Tk variables are accessed only from the main thread.
- Network and file-transfer work runs in daemon worker threads. Workers report progress and completion through the application's queue.Queue; the periodic UI event pump applies those messages.
- FTP operations are serialized: the UI controller rejects a second FTP task while one is active. The FTP session is therefore not shared concurrently between workers.
- Update checks and update downloads are independent background tasks. Their events must never clear the FTP busy state; only FTP task completion/error events may do that.
- Keep protocol parsing and transfer policy in ftp_client.py; keep release validation and download integrity checks in update_checker.py; keep widget construction and event coordination in app.py.

## Maintenance and commenting standard

- Every Python module should have a module docstring describing its responsibility and dependency boundary.
- Public classes and functions should have concise docstrings describing purpose, important inputs/outputs, and raised errors where non-obvious.
- Add inline comments for security decisions, concurrency assumptions, compatibility workarounds, and non-obvious algorithms. Do not add comments that merely restate the next line of code.
- Keep tests close to the behavior they protect. Network-facing tests should mock HTTP/FTP dependencies; no test should require real credentials or a live server.
- Keep application version values in src/ftp_explorer/__init__.py and pyproject.toml synchronized. The release workflow reads the runtime package version.
