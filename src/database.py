"""Write the pseudonymized, constrained research database."""
import hashlib
import hmac
import os
import secrets
from pathlib import Path

SCHEMA = """
CREATE TABLE patients (
    pid VARCHAR PRIMARY KEY, birth_date DATE, gender VARCHAR);
CREATE TABLE conditions (
    pid VARCHAR NOT NULL REFERENCES patients(pid),
    code VARCHAR NOT NULL, description VARCHAR, start_date DATE, stop_date DATE);
CREATE TABLE medications (
    pid VARCHAR NOT NULL REFERENCES patients(pid),
    code VARCHAR, drug_name VARCHAR NOT NULL, start_date DATE, stop_date DATE,
    stop_before_start BOOLEAN NOT NULL);
CREATE TABLE observations (
    pid VARCHAR NOT NULL REFERENCES patients(pid),
    code VARCHAR NOT NULL, description VARCHAR, obs_date DATE, type VARCHAR,
    value DOUBLE, text_value VARCHAR, unit VARCHAR, converted BOOLEAN NOT NULL,
    CHECK (type <> 'numeric' OR value IS NOT NULL),
    CHECK (code <> '4548-4' OR (unit = '%' AND value BETWEEN 2 AND 20)));
CREATE TABLE rejection_log (
    source VARCHAR NOT NULL, row_number BIGINT NOT NULL, reason VARCHAR NOT NULL);
CREATE TABLE ingestion_runs (
    run_at TIMESTAMPTZ NOT NULL, source VARCHAR NOT NULL,
    rows_read BIGINT, rows_kept BIGINT, rows_rejected BIGINT,
    CHECK (rows_read = rows_kept + rows_rejected));
"""

TABLES = ["patients", "conditions", "medications", "observations"]  # parent first


def build(con, path, source):
    """Copy the cleaned tables into a new file, replacing real IDs on the way."""
    key = os.environ.get("PSEUDONYM_KEY", "").encode() or secrets.token_bytes(32)
    con.create_function(
        "pseudo",
        lambda x: "P_" + hmac.new(key, x.encode(), hashlib.sha256).hexdigest()[:32],
        ["VARCHAR"], "VARCHAR")
    con.execute("CREATE TABLE ids AS SELECT pid, pseudo(pid) AS new_pid FROM patients")

    part = Path(f"{path}.part")  # renamed only when complete
    part.unlink(missing_ok=True)
    con.execute(f"ATTACH '{part.as_posix()}' AS safe")
    con.execute("USE safe")
    con.execute(SCHEMA)
    for t in TABLES:
        con.execute(f"""INSERT INTO safe.{t} BY NAME
            SELECT i.new_pid AS pid, x.* EXCLUDE (pid)
            FROM memory.main.{t} x JOIN memory.main.ids i USING (pid)""")
        con.execute(f"""INSERT INTO ingestion_runs SELECT now(), '{t}',
            (SELECT count(*) FROM memory.main.raw_{t}),
            (SELECT count(*) FROM safe.{t}),
            (SELECT count(*) FROM memory.main.rejections WHERE source = '{t}')""")
    con.execute("INSERT INTO rejection_log SELECT * FROM memory.main.rejections")
    con.execute("CREATE TABLE source_info (fingerprint VARCHAR NOT NULL)")
    con.execute("INSERT INTO source_info VALUES (?)", [source])
    con.execute("USE memory")
    con.execute("DETACH safe")
    part.replace(path)