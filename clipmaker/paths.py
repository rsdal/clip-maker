from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
STATE_FOLDER = PACKAGE_ROOT / ".state"
PROXY_FOLDER = STATE_FOLDER / "proxies"
