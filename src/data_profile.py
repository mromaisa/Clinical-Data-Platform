"""Step 1: profile the four CSVs. Usage: python profile_data.py ./data
Prints counts and formats only, never names, addresses or patient IDs."""
import sys
from pathlib import Path
# import numpy as np

import duckdb

print("=== Data profile for", sys.argv[1])
folder = Path(sys.argv[1])
con = duckdb.connect()


def rows(sql):
    return con.execute(sql).fetchall()


columns = {}
for table in ["patients", "conditions", "medications", "observations"]:
    path = str(folder / f"{table}.csv").replace("'", "''")
    con.execute(f"CREATE TABLE {table} AS SELECT * FROM "
                f"read_csv('{path}', all_varchar=true, header=true)")
    cols = [r[0] for r in rows(f"DESCRIBE {table}")]
    columns[table] = {c.upper() for c in cols}
    total = rows(f"SELECT COUNT(*) FROM {table}")[0][0]
    distinct = rows(f"SELECT COUNT(*) FROM (SELECT DISTINCT * FROM {table})")[0][0]
    print(f"\n=== {table}: {total} rows, {total - distinct} exact duplicates")
    print("columns:", cols)
    for c in cols:
        blank = rows(f"""SELECT COUNT(*) FROM {table}
                         WHERE "{c}" IS NULL OR trim("{c}") = ''""")[0][0]
        if blank:
            print(f"  blank {c}: {blank}")
    for c in cols:
        if c.upper() in {"BIRTHDATE", "START", "STOP", "DATE"}:
            shapes = rows(f"""SELECT regexp_replace("{c}", '[0-9]', '9', 'g'), COUNT(*)
                              FROM {table} WHERE "{c}" IS NOT NULL
                              GROUP BY 1 ORDER BY 2 DESC LIMIT 8""")
            print(f"  date shapes {c}: {shapes}")


def has(table, *names):
    missing = set(names) - columns[table]
    if missing:
        print(f"\n!! {table} has no column(s) {missing}; check skipped")
    return not missing


for t in ["conditions", "medications", "observations"]:
    if has(t, "PATIENT") and has("patients", "ID"):
        n = rows(f"""SELECT COUNT(*) FROM {t} x WHERE NOT EXISTS
                     (SELECT 1 FROM patients p WHERE p.Id = x.PATIENT)""")[0][0]
        print(f"\n{t}: {n} rows with an unknown or blank patient")

if has("medications", "DESCRIPTION"):
    print("\nMetformin descriptions:")
    for r in rows("""SELECT DESCRIPTION, COUNT(*) FROM medications
                     WHERE lower(DESCRIPTION) LIKE '%metformin%'
                     GROUP BY 1 ORDER BY 2 DESC"""):
        print(" ", r)

if has("observations", "CODE", "UNITS", "VALUE"):
    print("\nHbA1c (units, rows, non-numeric, min, max):")
    for r in rows("""SELECT UNITS, COUNT(*),
                     COUNT(*) FILTER (WHERE TRY_CAST(VALUE AS DOUBLE) IS NULL),
                     MIN(TRY_CAST(VALUE AS DOUBLE)), MAX(TRY_CAST(VALUE AS DOUBLE))
                     FROM observations WHERE trim(CODE) = '4548-4'
                     GROUP BY 1 ORDER BY 2 DESC"""):
        print(" ", r)

# print("=== Data checks by Claude for", sys.argv[1])
# con = duckdb.connect()
# for t in ["conditions", "medications", "observations"]:
#     path = (Path(sys.argv[1]) / f"{t}.csv").as_posix().replace("'", "''")
#     con.execute(f"CREATE VIEW {t} AS SELECT * FROM read_csv('{path}', all_varchar=true)")


def show(title, sql):
    print(f"\n== {title}")
    for row in con.execute(sql).fetchall():
        print(row)


show("types and blank units", """SELECT TYPE, COUNT(*),
     COUNT(*) FILTER (WHERE UNITS IS NULL) FROM observations GROUP BY TYPE""")
show("tests with more than one unit", """SELECT CODE,
     string_agg(DISTINCT coalesce(UNITS, '(blank)'), ' | '), COUNT(*)
     FROM observations GROUP BY CODE
     HAVING COUNT(DISTINCT coalesce(UNITS, '(blank)')) > 1""")
for t in ["conditions", "medications"]:
    show(f"{t}: impossible dates, stop before start", f"""SELECT
         COUNT(*) FILTER (WHERE TRY_CAST(left(START, 10) AS DATE) IS NULL),
         COUNT(*) FILTER (WHERE STOP IS NOT NULL AND TRY_CAST(left(STOP, 10) AS DATE) IS NULL),
         COUNT(*) FILTER (WHERE TRY_CAST(left(STOP, 10) AS DATE) < TRY_CAST(left(START, 10) AS DATE))
         FROM {t}""")
show("observations: impossible dates", """SELECT COUNT(*) FROM observations
     WHERE TRY_CAST(left(DATE, 10) AS DATE) IS NULL""")
show("drug descriptions", """SELECT DESCRIPTION, COUNT(*) FROM medications
     GROUP BY 1 ORDER BY 1""")



con.close()