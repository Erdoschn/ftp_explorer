# FTP Explorer
A lightweight desktop FTP browser built with Python and Tkinter. The interface supports English and Simplified Chinese, FTPS-first connections, update notifications, remote directory navigation, Modified-column sorting, and file downloads.

## Features
- Explicit FTPS (AUTH TLS + protected data channel) is attempted first. Plain FTP fallback is offered only when the server explicitly rejects AUTH TLS; certificate, TLS negotiation, network, and login failures never trigger downgrade. Fallback requires user confirmation and warns that credentials and data will be unencrypted.
- FTP URL connection (\`ftp://username:password@host:port/path\`)
- Passive mode toggle
- MLSD directory listing with a traditional \`LIST\` fallback
- Double-click folders to navigate; use **Up** to go to the parent directory
- Click **Modified** to alternate between newest-first and oldest-first
- Download selected files
- English / 中文 interface
- Downloads are written to a temporary file and moved into place only after a successful transfer
- Checks GitHub Releases at startup; choose Install now or Later, with an optional one-week reminder pause.

## Download for Windows
The next tagged GitHub Release provides two ways to use the same application:
- **Installer** — \`FTPExplorer-Setup-<version>.exe\`. Installs for the current Windows user under Local AppData, creates a Start Menu shortcut, optionally creates a desktop shortcut, and registers a normal Windows uninstaller. It does not require administrator privileges. Your settings under \`%LOCALAPPDATA%\\FTPExplorer\` are kept when the app is uninstalled.
- **Portable** — \`FTPExplorer-Portable.zip\`. Extract the ZIP and run \`FTPExplorer.exe\`; no installation is required.

The release also includes the standalone \`FTPExplorer.exe\` asset for compatibility with the built-in updater. The updater continues to replace the running executable in place, which works with both the per-user installer location and a writable portable folder. If the executable is in a protected folder, Windows may prevent replacement; use the installer or move the portable copy to a writable folder.
Every push to \`main\` builds the Windows executable and installer as a GitHub Actions artifact. Version tags such as \`v0.2.0\` trigger a GitHub Release containing both distribution formats.

## Run from source
Python 3.10 or later is recommended. Tkinter is included with most standard Windows Python installations.
\`\`\`powershell
$env:PYTHONPATH = "src"
python -m ftp_explorer
\`\`\`
Run tests:
\`\`\`powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
\`\`\`
Build locally on Windows:
\`\`\`powershell
python -m pip install --upgrade pyinstaller
python -m PyInstaller --noconfirm --clean --onefile --windowed --name FTPExplorer --paths src launcher.py
\`\`\`
The executable will be created at \`dist/FTPExplorer.exe\`. To build the installer, install Inno Setup 6 and run:
\`\`\`powershell
iscc /DAppVersion=0.2.0 installer/FTPExplorer.iss
\`\`\`

## Privacy and security
FTPS certificate validation uses the operating system's default trusted CA store. Invalid certificates are not silently accepted. Plain FTP is unencrypted and should be used only when explicitly accepted, preferably on a trusted network. The updater contacts the GitHub Releases API at startup; it does not send FTP credentials or remote directory listings. The one-week reminder preference is stored locally in the user's application-data directory. FTP credentials are not written to this settings file.
The project does not contain server credentials. Do not commit real FTP URLs, passwords, downloaded files, or private server listings.

## Project structure
\`\`\`text
src/ftp_explorer/
  app.py          Tkinter UI and background task coordination
  ftp_client.py   FTP protocol, URL parsing, listing and download operations
  i18n.py         English / Chinese translations
  sorting.py      Modified timestamp parsing and sorting
  update_checker.py  GitHub Releases update checks and portable EXE updates
  __main__.py     Application entry point
installer/
  FTPExplorer.iss Inno Setup installer definition
tests/            Offline unit tests
.github/workflows/ Windows build and release automation
\`\`\`

## Current limitations
- FTPS is explicit FTPS on the FTP control port (normally 21); implicit FTPS on port 990 is not implemented. SFTP is a different protocol and is not supported.
- \`LIST\` output is server-specific; common Unix and Windows formats are parsed, but unusual formats may not expose all metadata correctly.
- Timestamps from traditional \`LIST\` output may omit timezone or year information and are therefore approximate.
