"""Stage the original, user-approved FTP Explorer icon assets.

The source PNG and ICO are the design authority. This script deliberately
performs no drawing, resizing, recoloring, or re-encoding.
"""

# 模块职责：图标资源准备脚本：把已批准的原始 PNG/ICO 原样复制到构建所需位置并校验字节一致。
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "assets" / "source"
ASSETS = ROOT / "assets"

SOURCE_PNG = SOURCE / "ftp_explorer_icon.png"
SOURCE_ICO = SOURCE / "ftp_explorer_icon.ico"
OUTPUT_PNG = ASSETS / "app_icon.png"
OUTPUT_ICO = ASSETS / "app_icon.ico"


def main() -> None:
    """Copy the approved source files byte-for-byte into build locations."""
    missing = [path for path in (SOURCE_PNG, SOURCE_ICO) if not path.is_file()]
    if missing:
        names = ", ".join(str(path.relative_to(ROOT)) for path in missing)
        raise FileNotFoundError(f"Required original icon source file(s) missing: {names}")

    ASSETS.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SOURCE_PNG, OUTPUT_PNG)
    shutil.copyfile(SOURCE_ICO, OUTPUT_ICO)

    # Verify that the build assets are exact copies, not regenerated variants.
    for source, output in ((SOURCE_PNG, OUTPUT_PNG), (SOURCE_ICO, OUTPUT_ICO)):
        if source.read_bytes() != output.read_bytes():
            raise RuntimeError(f"Icon staging verification failed: {output}")

    print(f"Staged original icon files: {OUTPUT_PNG} and {OUTPUT_ICO}")


if __name__ == "__main__":
    main()
