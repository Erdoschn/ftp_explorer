"""PyInstaller entry point for the FTP Explorer package."""

# 模块职责：启动器：负责冻结版启动参数处理，并把正常启动交给应用入口。

import os
import subprocess
import sys


def main() -> None:
    # This mode validates the frozen executable's Python runtime and imports
    # without opening a window. The updater uses it before replacing the app.
    if "--update-self-test-spawn-child" in sys.argv:
        # Exercise the same-path relaunch case used after the updater replaces
        # FTPExplorer.exe. A fresh onefile process must reset inherited bootloader state.
        environment = os.environ.copy()
        environment["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        result = subprocess.run(
            [sys.executable, "--update-self-test"],
            env=environment,
            timeout=45,
            check=False,
        )
        raise SystemExit(result.returncode)

    if "--update-self-test" in sys.argv:
        import tkinter  # noqa: F401
        from ftp_explorer.app import FTPExplorerApp  # noqa: F401
        return

    from ftp_explorer.__main__ import main as run_app
    run_app()


if __name__ == "__main__":
    main()
