"""``open_in_editor`` — launches ``$EDITOR`` on a file and waits for it to
close (§CLI: `benchmark add`/`review`).

A thin wrapper so ``workflow.py`` can inject a stand-in in tests instead of
actually launching an editor.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path


def open_in_editor(path: Path) -> None:
    editor = os.environ.get("EDITOR", "vi")
    subprocess.run([editor, str(path)], check=True)


__all__ = ["open_in_editor"]
