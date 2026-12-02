import os
from pathlib import Path
from uuid import UUID


def document_path(root: Path, project_id: UUID, document_id: UUID) -> Path:
    return root / project_id.hex / f"{document_id.hex}.pdf"


def staged_path(path: Path) -> Path:
    return path.with_suffix(".deleting")


def stage_removal(path: Path) -> None:
    try:
        path.replace(staged_path(path))
    except FileNotFoundError:
        # A previous attempt may already have staged the file.
        pass


def restore_staged_pdf(path: Path) -> None:
    staged = staged_path(path)
    if staged.is_file() and not path.exists():
        staged.replace(path)


def save_pdf(path: Path, content: bytearray) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(path, "xb", opener=lambda name, flags: os.open(name, flags, 0o600)) as stream:
        stream.write(content)


def remove_pdf(path: Path) -> None:
    path.unlink(missing_ok=True)
    staged_path(path).unlink(missing_ok=True)
    try:
        path.parent.rmdir()
    except OSError:
        # Other documents or a concurrent upload can still use this directory.
        pass
