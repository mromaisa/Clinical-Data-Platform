"""Bad inputs, including the four examples named in the task."""
import duckdb
import pytest

from helpers import clean, person, write
from ingest import IngestError
from queries import QUESTION, REFUSED, cohort
from run import build_database


def check_rejected(tmp_path, table, row, reason):
    """The bad row is logged with its reason and the good patient still counts."""
    p = person()
    p[table].append(row)
    con = clean(write(tmp_path / "d", p))
    assert con.execute("SELECT source, reason FROM rejections").fetchall() == [(table, reason)]
    assert con.execute(QUESTION).fetchall()[0][0] == 1


def test_lab_result_in_wrong_unit(tmp_path):
    """Task example: HbA1c in mg/dL cannot be compared, so it is rejected."""
    check_rejected(tmp_path, "observations",
                   "2020-03-01,A,4548-4,HbA1c,6,mg/dL,numeric", "unsupported_unit")


def test_impossible_date(tmp_path):
    """Task example: 30 February does not exist."""
    check_rejected(tmp_path, "medications", "2020-02-30,,A,1,Aspirin", "invalid_start_date")


def test_record_for_unknown_patient(tmp_path):
    """Task example: a diagnosis for someone not in patients.csv."""
    check_rejected(tmp_path, "conditions", "2020-01-01,,NOBODY,1,Other", "unknown_patient")


def test_query_built_to_single_out_one_patient(tmp_path, monkeypatch):
    """Task example: 10 and 11 are both allowed counts, but together expose one person."""
    people = [person(pid=f"P{i}") for i in range(10)]
    people.append(person(pid="ODD-ONE", diagnosed=None))
    folder = write(tmp_path / "d", *people)
    monkeypatch.chdir(tmp_path)
    build_database(folder)
    con = duckdb.connect("output/clinical.duckdb", read_only=True)
    assert cohort(con, [("diagnosis", "44054006"), ("drug", "metformin")]) == 10
    assert cohort(con, [("drug", "metformin")]) == REFUSED


def test_implausible_value(tmp_path):
    """HbA1c of 58% is almost certainly a unit mistake."""
    check_rejected(tmp_path, "observations",
                   "2020-03-01,A,4548-4,HbA1c,58,%,numeric", "implausible_hba1c")


def test_missing_file(tmp_path):
    """The run stops instead of giving an answer from three files."""
    folder = write(tmp_path / "d", person())
    (folder / "patients.csv").unlink()
    with pytest.raises(IngestError):
        clean(folder)


@pytest.mark.parametrize("filters", [[], [("sql", "x")], [("hba1c", "value > 0")],
                                     [("drug", "a")] * 4],
                         ids=["none", "unknown_kind", "custom_threshold", "too_many"])
def test_disallowed_query(filters):
    """Researchers cannot invent filters or thresholds, or stack more than three."""
    with pytest.raises(ValueError):
        cohort(None, filters)