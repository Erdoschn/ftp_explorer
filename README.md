# FTP Explorer

A lightweight desktop FTP browser built with Python and Tkinter. The interface supports English and Simplified Chinese, remote directory navigation, Modified-column sorting, and file downloads.

## Features

- FTP URL connection (`ftp://username:password@host:port/path`)
- Passive mode toggle
- MLSD directory listing with a traditional `LIST` fallback
- Double-click folders to navigate; use **Up** to go to the parent directory
- Click **Modified** to alternate between newest-first and oldest-first
- Download selected files
- English / 中文 interface
- Downloads are written to a temporary file and moved into place only after a successful transfer

## Download for Windows

Open the repository's **Releases** page and download `FTPExplorer.exe` from the latest release. The executable is a portable single-file application; it does not currently use an installer wizard.

Every push to `main` also builds an EXE artifact in GitHub Actions. Version tags such as `v0.1.0` trigger a GitHub Release containing the Windows executable.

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
python -m PyInstaller --noconfirm --clean --onefile --windowed --name FTPExplorer --paths src src/ftp_explorer/__main__.py
```

The executable will be created at `dist/FTPExplorer.exe`.

## Security notice

This initial version uses **plain FTP**, not FTPS or SFTP. Standard FTP does not encrypt credentials or file contents. Do not use it to transfer passwords or sensitive files over untrusted networks. The application does not intentionally save FTP credentials to disk, but credentials embedded in the URL are visible in the URL field while the application is open. Confirm the server's supported secure protocol before using this client for sensitive transfers.

The project does not contain server credentials. Do not commit real FTP URLs, passwords, downloaded files, or private server listings.

## Project structure

```text
src/ftp_explorer/
  app.py          Tkinter UI and background task coordination
  ftp_client.py   FTP protocol, URL parsing, listing and download operations
  i18n.py         English / Chinese translations
  sorting.py      Modified timestamp parsing and sorting
  __main__.py     Application entry point
tests/            Offline unit tests
.github/workflows/ Windows build and release automation
```

## Current limitations

- Only FTP is implemented. FTPS/SFTP support is not claimed.
- `LIST` output is server-specific; common Unix and Windows formats are parsed, but unusual formats may not expose all metadata correctly.
- Timestamps from traditional `LIST` output may omit timezone or year information and are therefore approximate.
