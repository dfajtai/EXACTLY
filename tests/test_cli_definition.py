from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

import pytest

from exactly.cli import main
from exactly.cli.exit_codes import EXIT_CHANGES, EXIT_OK, EXIT_USAGE
from exactly.infrastructure.storage import SnapshotStore

Make = Callable[..., Path]

HEADER = ["Adóazonosító \njel", "Név", "Bér", "TAJ", "Aktuális dátum"]


@pytest.fixture
def months(make_workbook: Make, tmp_path: Path) -> tuple[Path, Path]:
    jan = make_workbook(
        tmp_path / "jan.xlsx",
        [
            HEADER,
            ["8000000001", "Anna", 500, "111", "2024-01-31"],
            ["8000000002", "Béla", 600, "222", "2024-01-31"],
            ["8000000003", "Cecil", 700, "333", "2024-01-31"],
        ],
    )
    feb = make_workbook(
        tmp_path / "feb.xlsx",
        [
            HEADER,
            ["8000000001", "Anna", 550, "111", "2024-02-29"],
            ["8000000002", "Béla", 600, "222", "2024-02-29"],
            ["8000000003", "Cecil", 700, "333", "2024-02-29"],
        ],
    )
    return jan, feb


@pytest.fixture
def definition_file(months: tuple[Path, Path], tmp_path: Path) -> Path:
    """A suggested definition, edited like a user would: key, exclude."""
    path = tmp_path / "def.json"
    assert main(["define", str(months[0]), "--output", str(path), "--name", "hr"]) == EXIT_OK
    data = json.loads(path.read_text(encoding="utf-8"))
    for column in data["tables"][0]["columns"]:
        if column["name"] == "Adóazonosító jel":
            column["role"] = "key"
        if column["name"] == "TAJ":
            column["role"] = "exclude"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_define_prints_json_without_output(
    months: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["define", str(months[0])]) == EXIT_OK

    data = json.loads(capsys.readouterr().out)
    columns = {c["name"]: c for c in data["tables"][0]["columns"]}
    assert columns["Bér"]["type"] == "integer"
    assert columns["Aktuális dátum"]["role"] == "ignore"
    assert "Adóazonosító jel" in columns


def test_define_with_output_prints_a_summary(
    months: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "d.json"

    assert main(["define", str(months[0]), "--output", str(target)]) == EXIT_OK

    out = capsys.readouterr().out
    assert "Definition saved to" in out
    assert "looks like a 'today' column" in out
    assert "Columns with unique values" in out
    assert target.is_file()


def test_diff_with_definition_ignores_columns_and_uses_its_key(
    months: tuple[Path, Path], definition_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = months

    code = main(["diff", str(old), str(new), "--definition", str(definition_file)])

    out = capsys.readouterr().out
    assert code == EXIT_OK
    assert "Ignored columns: Aktuális dátum" in out
    assert "Bér: 500 -> 550" in out
    assert "Aktuális" not in out.split("Modified rows:")[1]


def test_without_the_definition_the_volatile_column_is_noise(
    months: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = months

    main(["diff", str(old), str(new), "--key", "Adóazonosító jel"])

    assert "3 modified rows" in capsys.readouterr().out


def test_snapshot_with_definition_excludes_and_ignores(
    months: tuple[Path, Path], definition_file: Path, tmp_path: Path
) -> None:
    jan = months[0]
    db = tmp_path / "p.db"

    assert main(["snapshot", str(jan), "--definition", str(definition_file), "--db", str(db)]) == 0

    with SnapshotStore(db) as store:
        assert store.dataset_names() == ["hr"]
        info = store.list_snapshots("hr")[0]
        assert "TAJ" not in info.columns
        assert "Aktuális dátum" in info.columns
        assert store.key_columns("hr") == ("Adóazonosító jel",)


def test_identical_data_apart_from_ignored_column_is_refused(
    make_workbook: Make, definition_file: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "p.db"
    rows = [HEADER, ["8000000001", "Anna", 500, "111", "2024-01-31"]]
    first = make_workbook(tmp_path / "a.xlsx", rows)
    rows[1][4] = "2024-02-29"
    second = make_workbook(tmp_path / "b.xlsx", rows)
    args = ["--definition", str(definition_file), "--db", str(db)]

    assert main(["snapshot", str(first), *args]) == EXIT_OK
    assert main(["snapshot", str(second), *args]) == EXIT_USAGE

    assert "same data" in capsys.readouterr().err


def test_diff_of_snapshots_can_ignore_columns_with_a_definition(
    months: tuple[Path, Path],
    definition_file: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db = tmp_path / "p.db"
    for path in months:
        main(["snapshot", str(path), "--definition", str(definition_file), "--db", str(db)])
    capsys.readouterr()

    main(["diff", "1", "2", "--db", str(db)])
    plain = capsys.readouterr().out
    code = main(
        ["diff", "1", "2", "--db", str(db), "--definition", str(definition_file), "--exit-code"]
    )
    ignoring = capsys.readouterr().out

    assert "3 modified rows" in plain
    assert code == EXIT_CHANGES
    assert "1 modified rows (1 cells)" in ignoring


def test_range_option_on_the_command_line(
    make_workbook: Make, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = [["noise"], ["id", "v"], [1, "a"], [2, "b"]]
    old = make_workbook(tmp_path / "o.xlsx", rows)
    rows[3][1] = "c"
    new = make_workbook(tmp_path / "n.xlsx", rows)

    code = main(["diff", str(old), str(new), "--key", "id", "--range", "A2:B", "--exit-code"])

    assert code == EXIT_CHANGES
    assert 'v: "b" -> "c"' in capsys.readouterr().out


def test_bad_range_is_a_usage_error(
    months: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["define", str(months[0]), "--range", "nonsense"])

    assert exit_info.value.code == EXIT_USAGE
    assert "not a valid range" in capsys.readouterr().err


def test_bad_definition_file_is_a_clean_error(
    months: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{}", encoding="utf-8")

    code = main(["diff", str(months[0]), str(months[1]), "--definition", str(bad)])

    assert code == EXIT_USAGE
    assert "bad.json" in capsys.readouterr().err
