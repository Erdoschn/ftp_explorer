"""PyInstaller entry point for the FTP Explorer package."""

import sys


def main() -> None:
    # This mode validates the frozen executable's Python runtime and imports
    # without opening a window. The updater uses it before replacing the app.
    if "--update-self-test" in sys.argv:
        import tkinter  # noqa: F401
        from ftp_explorer.app import FTPExplorerApp  # noqa: F401
        return

    from ftp_explorer.__main__ import main as run_app
    run_app()


if __name__ == "__main__":
    main()
