"""Ingestion: check the four files, then load them unchanged, as text."""
import csv
from pathlib import Path

import duckdb

# table: (required columns, other known columns)
SCHEMA = {
    "patients": ("ID BIRTHDATE GENDER",
                 "DEATHDATE SSN DRIVERS PASSPORT PREFIX FIRST LAST SUFFIX MAIDEN MARITAL RACE "
                 "ETHNICITY BIRTHPLACE ADDRESS CITY STATE COUNTY ZIP LAT LON "
                 "HEALTHCARE_EXPENSES HEALTHCARE_COVERAGE"),
    "conditions": ("START STOP PATIENT CODE DESCRIPTION", "ENCOUNTER"),
    "medications": ("START STOP PATIENT CODE DESCRIPTION",
                    "PAYER ENCOUNTER BASE_COST PAYER_COVERAGE DISPENSES TOTALCOST "
                    "REASONCODE REASONDESCRIPTION"),
    "observations": ("DATE PATIENT CODE DESCRIPTION VALUE UNITS TYPE", "ENCOUNTER"),
}


class IngestError(Exception):
    pass


def inspect(path, required, known):
    """Return (row count, warnings). Error messages never quote row contents."""
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.reader(f, strict=True)
            header = [h.upper() for h in next(reader, [])]
            if not header:
                raise IngestError(f"{path.name}: file is empty")
            if len(set(header)) != len(header):
                raise IngestError(f"{path.name}: repeated column name")
            missing = set(required.split()) - set(header)
            if missing:
                raise IngestError(f"{path.name}: missing columns {sorted(missing)}")
            count = 0
            for row in reader:
                if not row:
                    continue
                if len(row) != len(header):
                    raise IngestError(f"{path.name}: line {reader.line_num} has "
                                      f"{len(row)} fields, expected {len(header)}")
                count += 1
    except (UnicodeDecodeError, csv.Error, OSError) as e:
        raise IngestError(f"{path.name}: unreadable ({type(e).__name__})") from None
    if count == 0:
        raise IngestError(f"{path.name}: header only, no records")
    extra = set(header) - set(required.split()) - set(known.split())
    return count, [f"{path.name}: unexpected columns {sorted(extra)}, not used"] if extra else []


def load(con, folder):
    folder = Path(folder)
    if not folder.is_dir():
        raise IngestError(f"data folder not found: {folder}")
    paths = {t: folder / f"{t}.csv" for t in SCHEMA}
    missing = [p.name for p in paths.values() if not p.is_file()]
    if missing:
        raise IngestError(f"missing files: {', '.join(missing)}")

    for table, path in paths.items():
        expected, warnings = inspect(path, *SCHEMA[table])
        for w in warnings:
            print("WARNING", w)
        safe = path.as_posix().replace("'", "''")
        try:
            con.execute(f"""CREATE TABLE raw_{table} AS
                SELECT row_number() OVER () AS rn, * FROM read_csv('{safe}',
                all_varchar=true, header=true, delim=',', quote='"', escape='"')""")
        except duckdb.Error as e:  # the full message could contain patient data
            raise IngestError(f"{path.name}: could not load ({type(e).__name__})") from None
        loaded = con.execute(f"SELECT count(*) FROM raw_{table}").fetchall()[0][0]
        if loaded != expected:
            raise IngestError(f"{path.name}: {expected} records in file, {loaded} loaded")
        print(f"ingested {path.name}: {loaded} rows")