"""Catalog types: which workbooks are tracked and what they looked like last."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CatalogEntry:
    """One registered workbook.

    Paths are absolute, so batch runs work from any folder.

    Attributes:
        id: Stable number, never reused.
        name: Display name.
        source_path: The workbook.
        project_path: The project (database) the snapshots go to.
        definition_path: Definition file used to read the workbook, if any.
        table_id: Table of the definition to use (``None``: the only one).
        key_columns: Key columns for a workbook without a definition key.
        dataset: Dataset name in the project; ``None`` until decided by the
            definition or the file name at the first snapshot.
        enabled: Batch runs skip disabled entries.
        note: Free text.
        size: Size of the file when last seen.
        modified_at: Modification time (UTC) when last seen.
        sha256: Hash of the file when last hashed.
        owner: File system owner when last seen, if known.
        last_checked: When the file was last looked at (UTC).
        last_snapshot: Number of the latest snapshot this entry produced.
        mode: ``"file"`` (every change of the file is a version) or ``"sheets"`` (the
            sheets of the workbook are the versions: a change adds the sheets not
            stored yet).
    """

    id: int
    name: str
    source_path: str
    project_path: str
    definition_path: str | None = None
    table_id: str | None = None
    key_columns: tuple[str, ...] = ()
    dataset: str | None = None
    enabled: bool = True
    note: str | None = None
    size: int | None = None
    modified_at: str | None = None
    sha256: str | None = None
    owner: str | None = None
    last_checked: str | None = None
    last_snapshot: int | None = None
    mode: str = "file"


@dataclass(frozen=True)
class EntryResult:
    """What a batch run did with one catalog entry.

    Attributes:
        entry_id: The entry.
        name: Its display name.
        status: ``updated``, ``unchanged``, ``skipped``, ``failed``, ``would-update``
            (dry run), or for ``compare`` runs ``changed`` and ``same``.
        message: A short human-readable detail.
        has_differences: For ``compare``: whether the latest snapshot differs
            from the previous one.
        output: For ``compare``: the report file that was written.
    """

    entry_id: int
    name: str
    status: str
    message: str = ""
    has_differences: bool = False
    output: str | None = None


@dataclass(frozen=True)
class ProjectRecord:
    """A project file listed in the catalog (the index of projects).

    Attributes:
        path: Absolute path of the project file.
        note: Free text.
        added_at: When it was first listed (UTC).
        last_opened: When it was last opened or changed from the program (UTC).
    """

    path: str
    note: str | None = None
    added_at: str | None = None
    last_opened: str | None = None
