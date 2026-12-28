"""Every query a researcher may run. Run: python3 src/queries.py"""
import sys

import duckdb

import guard

DB = "output/clinical.duckdb"

RESEARCH_PIDS = """
WITH first_met AS (
    SELECT pid, min(start_date) AS first_date FROM medications
    WHERE drug_name LIKE '%metformin%' GROUP BY pid)
SELECT f.pid FROM first_met f JOIN patients p USING (pid)
WHERE date_sub('year', p.birth_date, f.first_date) >= 18
  AND EXISTS (SELECT 1 FROM conditions c
              WHERE c.pid = f.pid AND c.code = '44054006')
  AND EXISTS (SELECT 1 FROM observations o
              WHERE o.pid = f.pid AND o.code = '4548-4'
                AND o.obs_date > f.first_date AND o.value > 5.7)
"""
QUESTION = f"SELECT count(*) FROM ({RESEARCH_PIDS})"

# Fixed bands: researchers cannot choose their own thresholds
HBA1C_BANDS = {"below 5.7": "value < 5.7",
               "5.7 to below 6.5": "value >= 5.7 AND value < 6.5",
               "6.5 and above": "value >= 6.5"}


REFUSED = "suppressed (fewer than 10, not present, or too close to an earlier answer)"


def release(n):
    """Privacy threshold: never disclose a count below 10."""
    return n if n >= 10 else REFUSED


def _pids(con, sql, params=()):
    return [r[0] for r in con.execute(sql, list(params)).fetchall()]


def _guarded(con, sql, params=()):
    # The required answer is recorded first, so later queries cannot block it
    # or be subtracted from it.
    research = _pids(con, RESEARCH_PIDS)
    guard.allowed(research)
    pids = _pids(con, sql, params)
    return len(set(pids)) if guard.allowed(pids) else REFUSED  # people, not rows


def research_answer(con):
    return _guarded(con, RESEARCH_PIDS)


def by_diagnosis(con, code):
    return cohort(con, [("diagnosis", code)])


def by_drug(con, name):
    """Exact ingredient name; combination products count for each ingredient."""
    return cohort(con, [("drug", name)])


def by_lab_test(con, code):
    return cohort(con, [("lab", code)])


def by_hba1c_band(con, band):
    return cohort(con, [("hba1c", band)])


# Approved cohort filters: each selects pseudonymous IDs; values are parameters
FILTERS = {
    "diagnosis": "SELECT pid FROM conditions WHERE code = ?",
    "drug": "SELECT pid FROM medications "
            "WHERE list_contains(string_split(drug_name, ' / '), lower(?))",
    "lab": "SELECT pid FROM observations WHERE code = ?",
    "hba1c": "SELECT pid FROM observations WHERE code = '4548-4' AND ",
}
MAX_FILTERS = 3


def cohort(con, filters):
    """Patients matching ALL filters, given as (kind, value) pairs."""
    if not 1 <= len(filters) <= MAX_FILTERS:
        raise ValueError(f"use 1 to {MAX_FILTERS} filters")
    parts, params = [], []
    for kind, value in filters:
        if kind not in FILTERS:
            raise ValueError(f"unknown filter: {kind}")
        if kind == "hba1c":
            if value not in HBA1C_BANDS:
                raise ValueError(f"band must be one of: {', '.join(HBA1C_BANDS)}")
            parts.append(FILTERS[kind] + HBA1C_BANDS[value])
        else:
            parts.append(FILTERS[kind])
            params.append(value)
    # INTERSECT keeps patients found by every filter, each counted once
    return _guarded(con, " INTERSECT ".join(parts), params)


def available(con):
    """Values a researcher can ask about: only those with 10 or more patients."""
    queries = {
        "diagnosis": "SELECT code, any_value(description), count(DISTINCT pid) "
                     "FROM conditions GROUP BY code",
        "drug": "SELECT name, '', count(DISTINCT pid) FROM (SELECT pid, "
                "unnest(string_split(drug_name, ' / ')) AS name FROM medications) GROUP BY name",
        "lab": "SELECT code, any_value(description), count(DISTINCT pid) "
               "FROM observations GROUP BY code",
    }
    return {kind: [r[:2] for r in con.execute(
                f"{q} HAVING count(DISTINCT pid) >= 10 ORDER BY 1").fetchall()]
            for kind, q in queries.items()}


USAGE = """Usage: python3 src/queries.py [command]
  research                main research question (default)
  diagnosis <code>        for example: diagnosis 44054006
  drug <name>             for example: drug metformin
  lab <code>              for example: lab 4548-4
  bands                   patients in each HbA1c band
  list                    values with 10 or more patients
  cohort <filter>...      up to 3, all must match, for example:
                          cohort diagnosis=44054006 drug=metformin 'hba1c=6.5 and above'"""


def run_command(con, args):
    command, values = (args[0], args[1:]) if args else ("research", [])
    single = {"diagnosis": by_diagnosis, "drug": by_drug, "lab": by_lab_test}
    if command == "research" and not values:
        print("Research answer:", research_answer(con))
    elif command == "bands" and not values:
        for band in HBA1C_BANDS:
            print(f"HbA1c {band}: {by_hba1c_band(con, band)}")
    elif command == "list" and not values:
        for kind, rows in available(con).items():
            print(f"\n== {kind}")
            for value, description in rows:
                print(f"{value}  {description or ''}")
    elif command == "cohort" and values:
        try:
            pairs = [tuple(v.split("=", 1)) for v in values]
            if any(len(p) != 2 for p in pairs):
                raise ValueError("write each filter as kind=value")
            print("Patients matching all filters:", cohort(con, pairs))
        except ValueError as e:
            sys.exit(f"{e}\n\n{USAGE}")
    elif command in single and values:
        value = " ".join(values)
        print(f"Patients, {command} {value}: {single[command](con, value)}")
    else:
        sys.exit(USAGE)


if __name__ == "__main__":
    try:
        connection = duckdb.connect(DB, read_only=True)
    except duckdb.IOException:
        sys.exit("No database found. Run first: python3 src/run.py <data folder>")
    run_command(connection, sys.argv[1:])