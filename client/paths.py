import os
import sqlite3
import tempfile
from pathlib import Path

runtime_dir = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
state = runtime_dir / "nekoims"
data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
data_dir = data_home / "nekoims"
history = data_dir / "messages.sqlite"


def legacy_history():
    persistent = data_home / "tello-desktop/messages.sqlite"
    return (
        persistent
        if persistent.is_file()
        else runtime_dir / "tello-ims/messages.sqlite"
    )


def open_history():
    data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    old_path = legacy_history()
    if not history.exists() and old_path.is_file():
        # Back up the live database, including committed WAL pages. Publish only a complete copy.
        with tempfile.NamedTemporaryFile(dir=data_dir) as temp:
            old = sqlite3.connect(old_path.as_uri() + "?mode=ro", uri=True)
            new = sqlite3.connect(temp.name)
            try:
                old.backup(new)
            finally:
                new.close()
                old.close()
            try:
                os.link(temp.name, history)
            except FileExistsError:
                pass
    return sqlite3.connect(history, isolation_level=None)
