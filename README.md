# FTP Explorer
A lightweight desktop FTP browser built with Python and Tkinter. The interface uses a clean, customer-oriented layout and supports English and Simplified Chinese, FTPS-first connections, update notifications, remote directory navigation, sorting on every file-list column, and file downloads.

## Features
- Explicit FTPS (AUTH TLS + protected data channel) is attempted first. Plain FTP fallback is offered only when the server explicitly rejects AUTH TLS; certificate, TLS negotiation, network, and login failures never trigger downgrade. Fallback requires user confirmation and warns that credentials and data will be unencrypted.
- FTP URL connection (`ftp://username:password@host:port/path`)
- Passive / Active data connection mode in Settings (Passive is the default and recommended for most networks)
- MLSD directory listing with a traditional `LIST` fallback
- Double-click folders to navigate; use **Up** to go to the parent directory
- Click any file-list column heading to alternate between ascending and descending order (A–Z / Z–A, small–large / large–small, oldest–newest / newest–oldest); unavailable values stay at the end
- Download selected files with live byte and percentage progress (when the server reports file size)
- Compact navigation toolbar with download action separated on the right
- Developer mode in Settings; connection logs are collapsed by default and shown only when developer mode is enabled
- Minimal, customer-oriented interface with an isolated, replaceable theme pack
- English / 中文 interface
- Downloads are written to a temporary file and moved into place only after a successful transfer
- Checks GitHub Releases at startup; choose Install now or Later, with an optional one-week reminder pause.\n- The updater verifies the downloaded executable can initialize Python and import the app before closing the current version; failed replacement restores the previous executable. New instances are launched with a reset PyInstaller environment, and the Windows CI tests a same-path restart.

## Download for Windows
The project publishes one file only: **`FTPExplorer.exe`**. Download it and run it directly; no installer or ZIP wrapper is provided.

Every push to `main` builds the standalone Windows executable and publishes it to the versioned GitHub Release named by `src/ftp_explorer/__init__.py`. Increment the application version for a new release. The built-in updater checks GitHub Releases, verifies the asset SHA-256 digest, and can either install the update or download the standalone EXE to the Windows Desktop.

## Run from source
Python 3.10 or later is recommended. Tkinter is included with most standard Windows Python installations.
```powershell
$env:PYTHONPATH = "src"
python -m ftp_explorer
```
Run tests:
```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```
Build locally on Windows:
```powershell
python -m pip install --upgrade pyinstaller
python -m PyInstaller --noconfirm --clean --onefile --windowed --name FTPExplorer --paths src launcher.py
```
The executable will be created at `dist/FTPExplorer.exe`. To build the installer, install Inno Setup 6 and run:
```powershell
iscc /DAppVersion=0.2.7 installer/FTPExplorer.iss
```

## Privacy and security
FTPS certificate validation uses the operating system's default trusted CA store. Invalid certificates are not silently accepted. Plain FTP is unencrypted and should be used only when explicitly accepted, preferably on a trusted network. The updater contacts the GitHub Releases API at startup; it does not send FTP credentials or remote directory listings. The one-week update reminder and developer-mode preference are stored locally in the user's application-data directory. Connection logs are hidden by default and are not transmitted. FTP credentials are not written to this settings file.
The project does not contain server credentials. Do not commit real FTP URLs, passwords, downloaded files, or private server listings.

## Architecture guide

For a detailed Chinese explanation of module responsibilities, call flows, threading, download finalization, theme extensions, tests, and the Windows release pipeline, see [docs/architecture.md](docs/architecture.md).

## Project structure
```text
src/ftp_explorer/
  app.py             UI controller and background task coordination
  ftp_client.py      FTP protocol, URL parsing, listing and download operations
  preferences.py     Local preferences, independent of Tkinter and FTP
  i18n.py            English / Chinese translations
  sorting.py         File-list sorting by name, type, size, and modified time
  update_checker.py  GitHub Releases update checks and portable EXE updates
  presentation/
    theme_loader.py  Theme-pack discovery and registration
    themes/minimal/  Default visual extension pack (tokens, ttk styles, manifest)
  __main__.py        Application entry point
installer/
  FTPExplorer.iss Inno Setup installer definition
tests/            Offline unit tests
.github/workflows/ Windows build and release automation
```

## Current limitations
- FTPS is explicit FTPS on the FTP control port (normally 21); implicit FTPS on port 990 is not implemented. SFTP is a different protocol and is not supported.
- `LIST` output is server-specific; common Unix and Windows formats are parsed, but unusual formats may not expose all metadata correctly.
- Timestamps from traditional `LIST` output may omit timezone or year information and are therefore approximate.
