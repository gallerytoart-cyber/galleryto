"""Remove expired order directories only; curated copies have a separate lifecycle."""
import shutil
import time
from uuid import UUID

def cleanup(config, queue):
    cutoff = time.time() - int(config.values["retention_days"]) * 86400
    root = (config.data / "orders").resolve()
    with queue.connect() as db:
        rows = db.execute("SELECT id FROM orders WHERE created<? AND status NOT IN ('queued','processing')",(cutoff,)).fetchall()
        for row in rows:
            oid = str(UUID(row["id"]))
            target = root / oid
            if target.is_symlink() or target.resolve().parent != root:
                continue
            if target.exists():
                shutil.rmtree(target)
            db.execute("DELETE FROM orders WHERE id=?", (oid,))
