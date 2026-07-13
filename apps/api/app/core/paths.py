import os
from pathlib import Path

_CAPABILITIES_FILENAME = "SYSTEM_CAPABILITIES.md"


def find_capabilities_file() -> Path:
    """Locate SYSTEM_CAPABILITIES.md robustly across dev and container layouts.

    The file lives at the repo root in local development (several levels above
    this module) but is copied to /app in the Docker image (only a few levels
    above). Rather than hard-coding a parent index — which raises IndexError
    when the layout is shallower than expected — walk up the directory tree and
    return the first match. An explicit override via SYSTEM_CAPABILITIES_PATH
    takes precedence. Never raises: callers handle a missing file when reading.
    """
    override = os.getenv("SYSTEM_CAPABILITIES_PATH")
    if override:
        return Path(override)

    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / _CAPABILITIES_FILENAME
        if candidate.exists():
            return candidate

    # Fall back to a repo-root-style guess; the reader tolerates a missing file.
    return here.parents[-1] / _CAPABILITIES_FILENAME
