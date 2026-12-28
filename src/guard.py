"""Differencing guard: refuse a group that differs from a released one by 1-9 patients."""
import json
import sqlite3
import threading

HISTORY = "output/query_history.sqlite"  # holds pseudonymous IDs only
_lock = threading.Lock()


def allowed(pids, record=True):
    pids = set(pids)
    if len(pids) < 10:
        return False
    with _lock:
        db = sqlite3.connect(HISTORY)
        try:
            db.execute("CREATE TABLE IF NOT EXISTS released (pids TEXT UNIQUE)")
            for (old,) in db.execute("SELECT pids FROM released"):
                if 0 < len(pids ^ set(json.loads(old))) < 10:
                    return False
            if record:
                db.execute("INSERT OR IGNORE INTO released VALUES (?)",
                           (json.dumps(sorted(pids)),))
                db.commit()
            return True
        finally:
            db.close()