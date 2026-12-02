"""State and actions of the project view, without any widgets."""

from __future__ import annotations

from pathlib import Path

from exactly.domain.definition import TableDef
from exactly.domain.filters import Filter
from exactly.domain.models import DatasetLog, DiffResult, SnapshotInfo
from exactly.errors import InputError
from exactly.infrastructure.reporting import format_html
from exactly.services.compare import compare_snapshots
from exactly.services.project import export_definition, stored_table_definition
from exactly.services.snapshot import snapshot_log


class ProjectView:
    """A project file opened for browsing its snapshots."""

    def __init__(self) -> None:
        """Start with no project."""
        self.path: Path | None = None
        self.logs: list[DatasetLog] = []

    def open_project(self, path: Path) -> None:
        """Open a project and list its datasets.

        Raises:
            InputError: If the file does not exist or holds no snapshots.
            StorageError: If it is not a usable project.
        """
        logs = snapshot_log(path)
        self.path = path
        self.logs = logs

    def snapshots(self) -> list[SnapshotInfo]:
        """All snapshots of all datasets, ordered by dataset and number."""
        return [info for log in self.logs for info in log.snapshots]

    def datasets(self) -> list[str]:
        """Names of the datasets in the open project."""
        return [log.name for log in self.logs]

    def stored_definition(self, dataset: str) -> TableDef | None:
        """The definition the latest snapshot of a dataset was taken with."""
        return stored_table_definition(self._require(), dataset)

    def diff(
        self, dataset: str, first: int, second: int, where: Filter | None = None
    ) -> tuple[str, DiffResult]:
        """Compare two snapshots of a dataset, optionally only the rows of a filter.

        Returns:
            The dataset name and the differences.

        Raises:
            InputError: If nothing is open or a snapshot does not exist.
            StorageError: If the project cannot be read.
        """
        return compare_snapshots(self._require(), dataset, first, second, where=where)

    def report_html(
        self, dataset: str, first: int, second: int, where: Filter | None = None
    ) -> str:
        """Return the HTML report comparing two snapshots of a dataset.

        Raises:
            InputError: If nothing is open or a snapshot does not exist.
            StorageError: If the project cannot be read.
        """
        path = self._require()
        name, result = compare_snapshots(path, dataset, first, second, where=where)
        return format_html(result, f"{name} #{first}", f"{name} #{second}")

    def export_definition(self, dataset: str, seq: int, output: Path) -> None:
        """Write the definition stored with a snapshot to a JSON file.

        Raises:
            InputError: If the snapshot was stored without a definition.
        """
        export_definition(self._require(), output, dataset, seq)

    def _require(self) -> Path:
        """The open project's path, or an error."""
        if self.path is None:
            raise InputError("Open a project first.")
        return self.path
