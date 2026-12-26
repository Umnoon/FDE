"""Settings come from the environment, with a local .env file for development."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "FDE data pack" / "fde-data-pack"

for _env in (ROOT / ".env", ROOT / "app" / ".env"):
    if not _env.exists():
        continue
    for line in _env.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.partition("=")
        if sep and not key.lstrip().startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def get(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


DATABASE_URL = get("DATABASE_URL",
                   "postgresql://support:local-dev-only@127.0.0.1:5433/support")
