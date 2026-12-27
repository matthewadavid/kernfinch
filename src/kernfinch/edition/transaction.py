"""Single-writer edition updates with rollback after an exception or a stopped process."""

import json
import re
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from shutil import copyfile, rmtree
from tempfile import mkdtemp
from threading import local
from time import strftime
from uuid import uuid4

from ..locking import locked
from ..model import LayoutError, digest, require
from ..output import LOCK

# Any chapter name that book.json can hold, so that every chapter of a book can be edited.
EDITABLE = re.compile(r"system\.json|pins\.json|manuscript/[\w-][\w.-]*\.(?:md|json)")
PICTURE = re.compile(r"art/[A-Za-z0-9][\w-]{0,60}-pic-\d+\.(?:png|jpg)")
HISTORY = re.compile(r"\.kernfinch/edition/(?:successors|forks|[0-9a-f]{64})\.json")
_active = local()


def history_folder(root):
    folder = Path(root).resolve() / ".kernfinch/edition"
    require(folder.resolve() == folder, "path", "The history folder cannot be linked")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def target(root, name):
    path = root / name
    require(
        (EDITABLE.fullmatch(name) or PICTURE.fullmatch(name) or HISTORY.fullmatch(name))
        and path.resolve() == path
        and not path.is_symlink(),
        "path",
        "Invalid edition transaction path",
        path=name,
    )
    return path


def checksum(path):
    return digest(path.read_bytes()) if path.exists() else None


def finish(pending):
    # This rename is the commit point. A leftover trash folder is never replayed.
    trash = pending.with_name(f".done-{uuid4().hex}")
    pending.rename(trash)
    rmtree(trash, ignore_errors=True)


def set_aside(root, pending, conflicts):
    """Keep the text from before an undone edit, for each file someone else changed."""
    folder = history_folder(root) / "set-aside" / f"{strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6]}"
    for i, name in conflicts:
        folder.mkdir(parents=True, exist_ok=True)
        if (pending / f"old-{i}").exists():
            copyfile(pending / f"old-{i}", folder / name.replace("/", "__"))
    return folder


def rollback(root, pending):
    """Undo an edit that did not finish. A file changed by someone else since is theirs: it
    stays as it is, and the others go back. Returns the names of such files, and the folder
    with their text from before the edit."""
    require(pending.is_dir() and not pending.is_symlink(), "journal", "Invalid recovery directory")
    entries = json.loads((pending / "journal.json").read_bytes())
    changes, conflicts = [], []
    for i, (name, old, new) in enumerate(entries):
        path = target(root, name)
        # A replacement still in staging never landed. Leave any newly arrived
        # user file at that name alone, even if it has the same contents.
        if new is not None and (pending / f"new-{i}").exists():
            continue
        current = checksum(path)
        if current == old:
            continue
        backup = pending / f"old-{i}"
        if current != new:
            conflicts.append((i, name))
            continue
        require(
            old is None or (not backup.is_symlink() and checksum(backup) == old),
            "journal",
            "The saved copy of this file is damaged, so the last edit cannot be undone. Check "
            "the file, then remove the folder .kernfinch/edition/.pending",
            path=name,
        )
        changes.append((path, backup if old is not None else None))
    for path, backup in reversed(changes):
        if backup is None:
            path.unlink()
        else:
            backup.replace(path)
    folder = set_aside(root, pending, conflicts) if conflicts else None
    finish(pending)
    return [name for _, name in conflicts], folder


def undo_stopped(root, pending):
    """Undo an edit that was stopped before it finished. Say so once when a file could not go
    back, as it may still hold a part of that edit."""
    kept, folder = rollback(root, pending)
    if kept:
        raise LayoutError(
            "recovered",
            "An edit was stopped before it finished, and has been undone. The files in kept were "
            "saved by someone else since, so they stay as they are and may still hold a part of "
            "that edit. Their text from before it is in the folder named by before. Check them, "
            "then repeat this call",
            path=kept[0],
            kept=kept,
            before=folder.relative_to(root).as_posix(),
        )


@contextmanager
def exclusive(root):
    """Serialize recovery and writes, including nested reads during composition."""
    with LOCK:
        if getattr(_active, "root", None) == root:
            yield
            return
        folder = history_folder(root)
        lock = folder / "write.lock"
        require(not lock.is_symlink(), "path", "Invalid project lock")
        with locked(lock):
            pending = folder / ".pending"
            if pending.exists() or pending.is_symlink():
                undo_stopped(root, pending)
            previous = getattr(_active, "root", None)
            _active.root = root
            try:
                yield
            finally:
                _active.root = previous


def guarded(operation):
    @wraps(operation)
    def run(root, *args, **kwargs):
        root = Path(root).resolve()
        with exclusive(root):
            return operation(root, *args, **kwargs)

    return run


def recover(root):
    # Keep reading a pristine or read-only edition free of side effects.
    root = Path(root).resolve()
    if (root / ".kernfinch/edition/.pending").exists():
        with exclusive(root):
            pass


@contextmanager
def transaction(root, plan):
    """Stage all payloads and originals before making the first visible change."""
    folder = history_folder(root)
    stage = Path(mkdtemp(dir=folder, prefix=".stage-"))
    pending = folder / ".pending"
    entries = []
    try:
        for i, (path, before, after) in enumerate(plan):
            name = path.relative_to(root).as_posix()
            target(root, name)
            if before is not None:
                (stage / f"old-{i}").write_bytes(before)
            if after is not None:
                (stage / f"new-{i}").write_bytes(after)
            entries.append(
                (
                    name,
                    digest(before) if before is not None else None,
                    digest(after) if after is not None else None,
                )
            )
        (stage / "journal.json").write_bytes(json.dumps(entries).encode())
        stage.rename(pending)
    except BaseException:
        rmtree(stage, ignore_errors=True)
        raise

    try:
        for i, (name, old, new) in enumerate(entries):
            path = target(root, name)
            require(
                checksum(path) == old, "stale_file", "The file changed during the write", path=name
            )
            if old == new:
                continue
            if new is None:
                path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                (pending / f"new-{i}").replace(path)
        yield
        finish(pending)
    except BaseException as exc:
        kept, folder = rollback(root, pending) if pending.exists() else ([], None)
        if kept:
            raise LayoutError(
                "stale_file",
                "This file was saved by someone else during the write. Their version is kept "
                "and this edit is undone. Read the file again, then repeat the edit",
                path=kept[0],
                kept=kept,
                before=folder.relative_to(root).as_posix(),
            ) from exc
        raise
