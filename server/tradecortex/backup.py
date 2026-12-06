"""Daily database backup (SPEC §12): python -m tradecortex.backup [folder] [days to keep]."""

from __future__ import annotations

import os
import sqlite3
import sys
import time
from pathlib import Path


def backup(db_path: str, folder: str, keep_days: int = 7) -> Path:
    out_dir = Path(folder)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"tradecortex-{time.strftime('%Y%m%d-%H%M%S')}.db"
    src = sqlite3.connect(db_path)
    dst = sqlite3.connect(target)
    with dst:
        src.backup(dst)  # consistent copy while the server keeps writing
    dst.close()
    src.close()
    cutoff = time.time() - keep_days * 86_400
    for old in out_dir.glob("tradecortex-*.db"):
        if old.stat().st_mtime < cutoff:
            old.unlink()
    return target


if __name__ == "__main__":
    folder = sys.argv[1] if len(sys.argv) > 1 else "/data/backups"
    keep = int(sys.argv[2]) if len(sys.argv) > 2 else 7
    print(backup(os.environ.get("TC_DB_PATH", "/data/tradecortex.db"), folder, keep))
