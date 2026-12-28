"""Correct inputs: the whole pipeline and the edge cases of the research question."""
import duckdb
import pytest

from helpers import HEADERS, answer, person, write
from queries import REFUSED, available, by_drug, cohort, release, research_answer
from run import build_database, ensure_database


def open_database():
    return duckdb.connect("output/clinical.duckdb", read_only=True)


def test_whole_pipeline_from_four_files(tmp_path, monkeypatch):
    """Ingest, clean, pseudonymize, store and query; no real ID or name is stored."""
    folder = write(tmp_path / "d", *[person(pid=f"REAL-ID-{i}") for i in range(10)])
    monkeypatch.chdir(tmp_path)
    build_database(folder)
    con = open_database()
    assert research_answer(con) == 10
    for table in HEADERS:
        stored = str(con.execute(f"SELECT * FROM {table}").fetchall())
        assert "REAL-ID" not in stored and "Testname" not in stored
    assert (tmp_path / "output" / "pipeline_report.txt").is_file()


CASES = {
    "qualifies": ({}, 1),
    "turns_18_on_start_day": ({"born": "2002-01-10"}, 1),
    "turns_18_day_after_start": ({"born": "2002-01-11"}, 0),
    "test_on_start_day": ({"tests": [("2020-01-10", "6.1", "%")]}, 0),
    "test_next_day": ({"tests": [("2020-01-11", "6.1", "%")]}, 1),
    "test_only_before_start": ({"tests": [("2019-12-01", "8.0", "%")]}, 0),
    "exactly_5_7": ({"tests": [("2020-03-01", "5.7", "%")]}, 0),
    "mmol_per_mol_converted": ({"tests": [("2020-03-01", "48", "mmol/mol")]}, 1),
    "no_type_2_diabetes": ({"diagnosed": None}, 0),
    "diagnosed_after_start": ({"diagnosed": "2021-01-01"}, 1),
    "earliest_prescription_was_as_child": (
        {"born": "2001-06-01", "met": ("2020-01-10", "2018-01-01")}, 0),
    "two_high_tests_count_once": (
        {"tests": [("2020-03-01", "6.1", "%"), ("2020-06-01", "7.0", "%")]}, 1),
}


@pytest.mark.parametrize("changes,expected", CASES.values(), ids=CASES.keys())
def test_research_rules(tmp_path, changes, expected):
    assert answer(write(tmp_path / "d", person(**changes))) == expected


@pytest.mark.parametrize("changes,expected", CASES.values(), ids=CASES.keys())
def test_research_rules(tmp_path, changes, expected):
    """Each case changes one detail of a qualifying patient (see its name)."""
    assert answer(write(tmp_path / "d", person(**changes))) == expected


def test_threshold_boundary():
    """A count of 10 is shown, 9 is not."""
    assert release(10) == 10
    assert release(9) == REFUSED


def test_counts_people_not_rows(tmp_path, monkeypatch):
    """Repeated prescriptions and results still count each patient once."""
    tests = (("2020-03-01", "6.1", "%"), ("2020-04-01", "6.2", "%"))
    people = [person(pid=f"P{i}", tests=tests, met=("2020-01-10", "2020-02-10"))
              for i in range(10)]
    folder = write(tmp_path / "d", *people)
    monkeypatch.chdir(tmp_path)
    build_database(folder)
    con = open_database()
    assert by_drug(con, "metformin") == 10
    assert cohort(con, [("lab", "4548-4")]) == 10
    assert cohort(con, [("hba1c", "5.7 to below 6.5")]) == 10


def test_database_rebuilds_only_when_data_changes(tmp_path, monkeypatch):
    """The same data is reused; changed data is rebuilt."""
    folder = write(tmp_path / "d", person())
    monkeypatch.chdir(tmp_path)
    assert ensure_database(folder) is True
    assert ensure_database(folder) is False
    write(folder, person(), person(pid="B"))
    assert ensure_database(folder) is True


def test_cohort_joins_tables_and_list_hides_rare_values(tmp_path, monkeypatch):
    """Filters are combined across tables; only values with 10+ patients are listed."""
    folder = write(tmp_path / "d", *[person(pid=f"P{i}") for i in range(10)])
    monkeypatch.chdir(tmp_path)
    build_database(folder)
    con = open_database()
    assert cohort(con, [("diagnosis", "44054006"), ("drug", "metformin")]) == 10
    assert [r[0] for r in available(con)["diagnosis"]] == ["44054006"]