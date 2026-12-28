"""Step 2: clean the four CSVs in memory. Usage: python clean.py ./data
Nothing is written to disk here, because patient IDs are still real."""
import re
import sys

import duckdb

from ingest import load

INGREDIENTS = """abemaciclib acetaminophen albuterol alendronic_acid alfentanil allopurinol alteplase
amiodarone amlodipine amoxicillin ampicillin aspirin astemizole atomoxetine atorvastatin atropine
calcium_carbonate canagliflozin captopril carbamazepine carvedilol cefaclor cefuroxime cetirizine
chlorpheniramine cholecalciferol ciprofloxacin cisplatin clavulanate clonazepam clopidogrel colchicine
cyclophosphamide cyclosporine desflurane dextromethorphan diazepam digoxin diphenhydramine docetaxel
donepezil dornase_alfa doxorubicin doxycycline doxylamine duloxetine epinephrine epirubicin epoetin_alfa
ethinyl_estradiol etonogestrel etoposide exemestane fentanyl ferrous_sulfate fexofenadine fluoxetine
fluticasone fulvestrant furosemide galantamine heparin hyaluronidase hydrochlorothiazide hydrocodone
hydrocortisone ibuprofen insulin_lispro isoflurane leucovorin letrozole levonorgestrel levothyroxine
liraglutide lisinopril loratadine losartan medroxyprogesterone memantine meperidine mestranol metformin
methotrexate methylphenidate midazolam milnacipran morphine naproxen neratinib nicotine nitrofurantoin
nitroglycerin norelgestromin norethynodrel ondansetron oxaliplatin oxycodone paclitaxel palbociclib
pancreatin penicillin_g penicillin_v phenazopyridine piperacillin prednisone pregabalin propofol
remifentanil ribociclib rocuronium sacubitril salmeterol sertraline simvastatin sodium_chloride
sufentanil tacrine tamoxifen tazobactam terfenadine trastuzumab valsartan verapamil vitamin_b_12
vitamin_k warfarin leuprolide zoledronic_acid""".replace("\n", " ").split(" ")

BRANDS = {
    "camila": "norethindrone", "errin": "norethindrone", "jolivette": "norethindrone",
    "estrostep": "ethinyl estradiol / norethindrone", "levora": "ethinyl estradiol / levonorgestrel",
    "seasonique": "ethinyl estradiol / levonorgestrel", "natazia": "dienogest / estradiol valerate",
    "norinyl": "mestranol / norethindrone", "ortho tri-cyclen": "ethinyl estradiol / norgestimate",
    "trinessa": "ethinyl estradiol / norgestimate", "yaz ": "drospirenone / ethinyl estradiol",
    "nuvaring": "ethinyl estradiol / etonogestrel", "mirena": "levonorgestrel",
    "kyleena": "levonorgestrel", "liletta": "levonorgestrel", "verzenio": "abemaciclib",
    "pulmozyme": "dornase alfa",
    "glucophage": "metformin", "glumetza": "metformin", "fortamet": "metformin",
    "riomet": "metformin", "janumet": "metformin / sitagliptin", "humulin": "insulin isophane / insulin regular",
}


def generic_name(description):
    text = " ".join(description.lower().split())
    for brand, name in BRANDS.items():
        if brand in text:
            return name
    found = [i.replace("_", " ") for i in INGREDIENTS
             if re.search(r"\b" + i.replace("_", " ") + r"\b", text)]
    return " / ".join(found) if found else text  # unmatched names stay visible


# (test code, unit found): (standard unit, factor, offset)
CONVERT = {
    ("4548-4", "mmol/mol"): ("%", 0.09148, 2.152),
    ("10834-0", "g/L"): ("g/dL", 1, 0),  # values show a wrong label, not g/L
    ("1920-8", "[iU]/L"): ("U/L", 1, 0),
    ("1742-6", "[iU]/L"): ("U/L", 1, 0),
    ("6768-6", "[iU]/L"): ("U/L", 1, 0),
    ("33914-3", "mL/min"): ("mL/min/{1.73_m2}", 1, 0),
}
STANDARD = {code: target for (code, _), (target, _, _) in CONVERT.items()}


def day(col):
    """Calendar date as written; NULL if malformed or impossible."""
    return (f"CASE WHEN regexp_full_match({col}, '\\d{{4}}-\\d{{2}}-\\d{{2}}(T.*)?') "
            f"THEN TRY_CAST(left({col}, 10) AS DATE) END")


def blank(col):
    return f"trim(coalesce({col}, '')) = ''"


def clean(folder):
    con = duckdb.connect()
    load(con, folder)
    con.create_function("generic_name", generic_name, ["VARCHAR"], "VARCHAR")
    con.execute("CREATE TABLE rejections(source VARCHAR, row_number BIGINT, reason VARCHAR)")

    def check(name, rules):
        cols = ", ".join(f'"{r[0]}"' for r in
                         con.execute(f"DESCRIBE raw_{name}").fetchall() if r[0] != "rn")
        cases = " ".join(f"WHEN {cond} THEN '{reason}'" for reason, cond in rules)
        con.execute(f"""CREATE TABLE checked_{name} AS SELECT *, CASE
            WHEN row_number() OVER (PARTITION BY {cols} ORDER BY rn) > 1 THEN 'exact_duplicate'
            {cases} END AS reason FROM raw_{name}""")
        con.execute(f"""INSERT INTO rejections SELECT '{name}', rn, reason
                        FROM checked_{name} WHERE reason IS NOT NULL""")

    unknown = ("unknown_patient",
               "coalesce(PATIENT, '') NOT IN (SELECT pid FROM patients)")
    bad_stop = ("invalid_stop_date", f"NOT {blank('STOP')} AND {day('STOP')} IS NULL")

    check("patients", [("missing_id", blank("Id")),
                       ("conflicting_patient_id",
                        "row_number() OVER (PARTITION BY Id ORDER BY rn) > 1"),
                       ("invalid_birth_date", f"NOT {blank('BIRTHDATE')} AND {day('BIRTHDATE')} IS NULL")])
    con.execute(f"""CREATE TABLE patients AS SELECT Id AS pid, {day('BIRTHDATE')} AS birth_date,
        GENDER AS gender FROM checked_patients WHERE reason IS NULL""")

    check("conditions", [unknown, ("missing_code", blank("CODE")),
                         ("invalid_start_date", f"NOT {blank('START')} AND {day('START')} IS NULL"), bad_stop])
    con.execute(f"""CREATE TABLE conditions AS SELECT PATIENT AS pid, trim(CODE) AS code,
        DESCRIPTION AS description, {day('START')} AS start_date, {day('STOP')} AS stop_date
        FROM checked_conditions WHERE reason IS NULL""")

    check("medications", [unknown, ("missing_drug", blank("DESCRIPTION")),
                          ("invalid_start_date", f"NOT {blank('START')} AND {day('START')} IS NULL"), bad_stop])
    con.execute(f"""CREATE TABLE medications AS SELECT PATIENT AS pid, trim(CODE) AS code,
        generic_name(DESCRIPTION) AS drug_name, {day('START')} AS start_date,
        {day('STOP')} AS stop_date,
        coalesce({day('STOP')} < {day('START')}, false) AS stop_before_start
        FROM checked_medications WHERE reason IS NULL""")

    # One standard unit per test: ours if listed, otherwise the most common one
    con.execute("CREATE TABLE conv(code VARCHAR, unit VARCHAR, factor DOUBLE, shift DOUBLE)")
    con.executemany("INSERT INTO conv VALUES (?, ?, ?, ?)",
                    [(c, u, f, s) for (c, u), (_, f, s) in CONVERT.items()])
    # ties are broken by name, so repeated runs pick the same unit
    con.execute("""CREATE TABLE standard AS SELECT code, unit FROM (
        SELECT trim(CODE) AS code, trim(UNITS) AS unit, count(*) AS n FROM raw_observations
        WHERE TYPE = 'numeric' GROUP BY 1, 2)
        QUALIFY row_number() OVER (PARTITION BY code ORDER BY n DESC, unit) = 1""")
    for code, unit in STANDARD.items():
        con.execute("DELETE FROM standard WHERE code = ?", [code])
        con.execute("INSERT INTO standard VALUES (?, ?)", [code, unit])

    check("observations", [
        unknown, ("missing_code", blank("CODE")),
        ("invalid_date", f"NOT {blank('DATE')} AND {day('DATE')} IS NULL"),
        ("missing_value", blank("VALUE")),
        ("non_numeric_value", "TYPE = 'numeric' AND NOT coalesce(isfinite(TRY_CAST(VALUE AS DOUBLE)), false)"),
        ("hba1c_not_numeric_type", "trim(CODE) = '4548-4' AND coalesce(TYPE, '') <> 'numeric'"),
        ("unsupported_unit", """TYPE = 'numeric' AND NOT EXISTS (SELECT 1 FROM standard s
            WHERE s.code = trim(raw_observations.CODE) AND (s.unit = trim(raw_observations.UNITS)
            OR EXISTS (SELECT 1 FROM conv c WHERE c.code = s.code
                       AND c.unit = trim(raw_observations.UNITS))))"""),
        ("implausible_hba1c", """trim(CODE) = '4548-4' AND CASE WHEN trim(UNITS) = 'mmol/mol'
            THEN 0.09148 * TRY_CAST(VALUE AS DOUBLE) + 2.152
            ELSE TRY_CAST(VALUE AS DOUBLE) END NOT BETWEEN 2 AND 20""")])
    con.execute(f"""CREATE TABLE observations AS SELECT o.PATIENT AS pid, trim(o.CODE) AS code,
        o.DESCRIPTION AS description, {day('o.DATE')} AS obs_date, o.TYPE AS type,
        CASE WHEN o.TYPE = 'numeric' THEN
             TRY_CAST(o.VALUE AS DOUBLE) * coalesce(c.factor, 1) + coalesce(c.shift, 0) END AS value,
        CASE WHEN o.TYPE <> 'numeric' THEN o.VALUE END AS text_value,
        CASE WHEN o.TYPE = 'numeric' THEN s.unit ELSE o.UNITS END AS unit,
        c.code IS NOT NULL AS converted
        FROM checked_observations o
        LEFT JOIN conv c ON c.code = trim(o.CODE) AND c.unit = trim(o.UNITS)
        LEFT JOIN standard s ON s.code = trim(o.CODE)
        WHERE o.reason IS NULL""")
    return con


def report(con):
    for t in ["patients", "conditions", "medications", "observations"]:
        read, kept, out = [con.execute(q).fetchone()[0] for q in (
            f"SELECT count(*) FROM raw_{t}", f"SELECT count(*) FROM {t}",
            f"SELECT count(*) FROM rejections WHERE source = '{t}'")]
        print(f"{t}: read {read}, kept {kept}, rejected {out}")
        assert read == kept + out, "rows unaccounted for"
    for source, reason, n in con.execute(
            "SELECT source, reason, count(*) FROM rejections GROUP BY ALL ORDER BY ALL").fetchall():
        print(f"rejected from {source}, {reason}: {n}")

    print()
    for label, q in {
        "medications that stop before they start (kept, flagged)":
            "SELECT count(*) FROM medications WHERE stop_before_start",
        "lab results with a unit converted or relabelled":
            "SELECT count(*) FROM observations WHERE converted",
        "medication rows whose drug name was standardized":
            """SELECT count(*) FROM checked_medications
               WHERE reason IS NULL AND generic_name(DESCRIPTION) <> DESCRIPTION""",
        "timestamps reduced to calendar dates (medication starts)":
            """SELECT count(*) FROM checked_medications
               WHERE reason IS NULL AND length(START) > 10""",
        "timestamps reduced to calendar dates (observations)":
            """SELECT count(*) FROM checked_observations
               WHERE reason IS NULL AND length(DATE) > 10""",
    }.items():
        print(f"{label}: {con.execute(q).fetchall()[0][0]}")
    print("drug names still containing digits:", [r[0] for r in con.execute(
        "SELECT DISTINCT drug_name FROM medications "
        "WHERE regexp_matches(drug_name, '[0-9]') AND drug_name <> 'vitamin b 12'").fetchall()])

    warnings = {f"{t}: blank {c}": f"SELECT count(*) FROM {t} WHERE {c} IS NULL" for t, c in [
        ("patients", "birth_date"), ("conditions", "start_date"),
        ("medications", "start_date"), ("observations", "obs_date")]}
    for t, c in [("conditions", "start_date"), ("medications", "start_date"),
                 ("observations", "obs_date")]:
        warnings[f"{t}: dated before birth"] = (
            f"SELECT count(*) FROM {t} JOIN patients USING (pid) WHERE {c} < birth_date")
    if "DEATHDATE" in [r[0].upper() for r in con.execute("DESCRIBE raw_patients").fetchall()]:
        warnings["patients: death before birth"] = (
            "SELECT count(*) FROM raw_patients WHERE TRY_CAST(DEATHDATE AS DATE) "
            "< TRY_CAST(BIRTHDATE AS DATE)")
    warnings["HbA1c: different descriptions"] = (
        "SELECT count(DISTINCT description) FROM observations WHERE code = '4548-4'")
    print()
    for label, q in warnings.items():
        print("CHECK", label, con.execute(q).fetchall()[0][0])
    for (source,) in con.execute("SELECT DISTINCT source FROM rejections").fetchall():
        total = con.execute(f"SELECT count(*) FROM raw_{source}").fetchall()[0][0]
        lost = con.execute("SELECT count(*) FROM rejections WHERE source = ?",
                           [source]).fetchall()[0][0]
        if lost > total * 0.01:
            print(f"WARNING {source}: {lost / total:.0%} of rows rejected, check the format")

    print("\nRanges before conversion (code, unit, min, median, max):")
    for r in con.execute("""SELECT CODE, UNITS, min(v), median(v), max(v) FROM
            (SELECT CODE, UNITS, TRY_CAST(VALUE AS DOUBLE) AS v FROM raw_observations)
            WHERE CODE IN (SELECT code FROM conv) GROUP BY ALL ORDER BY ALL""").fetchall():
        print(r)


if __name__ == "__main__":
    report(clean(sys.argv[1]))