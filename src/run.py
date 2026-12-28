"""Build the database: python3 src/run.py data"""
import contextlib
import hashlib
import io
import sys
from pathlib import Path

import duckdb

from clean import clean, report
from database import build
from guard import HISTORY
from ingest import SCHEMA, IngestError
from queries import DB

REPORT = "output/pipeline_report.txt"


def fingerprint(folder):
    """Changes when the data folder or any of its four files changes."""
    parts = []
    for table in SCHEMA:
        path = (Path(folder) / f"{table}.csv").resolve()
        info = path.stat() if path.is_file() else None
        parts.append(f"{path}|{info and (info.st_size, info.st_mtime_ns)}")
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def profile(con):
    print("\n== PROFILE: blank fields per column")
    for table in SCHEMA:
        cols = [r[0] for r in con.execute(f"DESCRIBE raw_{table}").fetchall() if r[0] != "rn"]
        counts = con.execute("SELECT " + ", ".join(
            f"""count(*) FILTER (WHERE trim(coalesce("{c}", '')) = '')""" for c in cols)
            + f" FROM raw_{table}").fetchall()[0]
        print(f"{table}:", {c: n for c, n in zip(cols, counts) if n} or "none")


def build_database(folder):
    Path("output").mkdir(exist_ok=True)
    for old in (DB, "output/rejection_log.csv", REPORT, HISTORY):
        Path(old).unlink(missing_ok=True)  # never leave stale results behind

    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            print("== INGESTION")
            con = clean(folder)
            profile(con)
            print("\n== CLEANING")
            report(con)
            build(con, DB, fingerprint(folder))
            con.execute("COPY rejections TO 'output/rejection_log.csv' (HEADER)")
            print("\n== DATABASE\nPatient IDs replaced; saved to", DB)
    finally:
        print(out.getvalue(), end="")
    Path(REPORT).write_text(out.getvalue())


def ensure_database(folder):
    """For the API: build only if missing or the data has changed."""
    if Path(DB).is_file():
        try:
            con = duckdb.connect(DB, read_only=True)
            try:
                stored = con.execute("SELECT fingerprint FROM source_info").fetchall()[0][0]
            finally:
                con.close()
            if stored == fingerprint(folder):
                return False
        except duckdb.Error:
            pass  # old or damaged file: rebuild
    build_database(folder)
    return True


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 src/run.py <data folder>")
    try:
        build_database(sys.argv[1])
    except IngestError as e:
        sys.exit(f"Ingestion failed: {e}")