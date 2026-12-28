"""Shared helpers: build tiny made-up datasets."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from clean import clean  # noqa: E402
from queries import QUESTION  # noqa: E402

HEADERS = {
    "patients": "Id,BIRTHDATE,GENDER,FIRST",
    "conditions": "START,STOP,PATIENT,CODE,DESCRIPTION",
    "medications": "START,STOP,PATIENT,CODE,DESCRIPTION",
    "observations": "DATE,PATIENT,CODE,DESCRIPTION,VALUE,UNITS,TYPE",
}


def person(pid="A", born="1980-01-01", diagnosed="2019-01-01", met=("2020-01-10",),
           tests=(("2020-03-01", "6.1", "%"),)):
    """Rows for one made-up patient. By default this patient qualifies."""
    return {
        "patients": [f"{pid},{born},F,Testname"],
        "conditions": [f"{diagnosed},,{pid},44054006,Diabetes"] if diagnosed else
                      [f"2019-01-01,,{pid},1,Other"],
        "medications": [f"{d}T08:00:00Z,,{pid},860975,Metformin 500 MG" for d in met],
        "observations": [f"{d}T23:00:00Z,{pid},4548-4,HbA1c,{v},{u},numeric"
                         for d, v, u in tests],
    }


def write(folder, *people):
    folder.mkdir(exist_ok=True)
    for table, header in HEADERS.items():
        rows = [row for p in people for row in p[table]]
        (folder / f"{table}.csv").write_text("\n".join([header, *rows]) + "\n")
    return folder


def answer(folder):
    return clean(folder).execute(QUESTION).fetchall()[0][0]