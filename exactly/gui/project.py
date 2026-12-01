"""State and actions of the project view, without any widgets."""

from __future__ import annotations

from pathlib import Path

from exactly.domain.definition import TableDef
from exactly.domain.models import ChangeKind, DatasetLog, SnapshotInfo
from exactly.errors import InputError
from exactly.infrastructure.reporting import format_html, format_text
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

    def changes(self, dataset: str, first: int | None, second: int) -> tuple[str, str]:
        """Describe what changed between two snapshots of a dataset.

        Args:
            dataset: Dataset name.
            first: Number of the older snapshot, or ``None`` if ``second`` is
                the first snapshot (nothing to compare with).
            second: Number of the newer snapshot.

        Returns:
            A one-line summary and the full text report.

        Raises:
            InputError: If nothing is open or a snapshot does not exist.
            StorageError: If the project cannot be read.
        """
        path = self._require()
        if first is None:
            return "First version: nothing to compare with.", ""
        name, result = compare_snapshots(path, dataset, first, second)
        added = sum(1 for c in result.changes if c.kind is ChangeKind.ADDED)
        removed = sum(1 for c in result.changes if c.kind is ChangeKind.REMOVED)
        modified = {c.key for c in result.changes if c.kind is ChangeKind.MODIFIED}
        summary = (
            f"{added} added, {removed} removed, {len(modified)} modified rows, "
            f"{result.unchanged_rows} unchanged"
        )
        return summary, format_text(result, f"{name} #{first}", f"{name} #{second}")

    def report_html(self, dataset: str, first: int, second: int) -> str:
        """Return the HTML report comparing two snapshots of a dataset.

        Raises:
            InputError: If nothing is open or a snapshot does not exist.
            StorageError: If the project cannot be read.
        """
        path = self._require()
        name, result = compare_snapshots(path, dataset, first, second)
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
