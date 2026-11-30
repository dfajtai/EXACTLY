import dataclasses

import pytest

from exactly.domain.models import Change, ChangeKind, Table


def test_added_change_has_no_cell_details() -> None:
    change = Change(ChangeKind.ADDED, key=(1,))

    assert change.column is None
    assert change.old is None
    assert change.new is None


def test_models_are_immutable() -> None:
    table = Table(columns=("id",), rows=((1,),))

    with pytest.raises(dataclasses.FrozenInstanceError):
        table.columns = ("other",)  # type: ignore[misc]
