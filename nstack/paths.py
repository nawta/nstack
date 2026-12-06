import os
import subprocess
from pathlib import Path


def repo_root():
    return Path(__file__).resolve().parent.parent


def home():
    return Path(os.environ.get("NSTACK_HOME_OVERRIDE", os.environ.get("HOME", "~"))).expanduser()


def state_root():
    override = os.environ.get("NSTACK_STATE_ROOT")
    if override:
        return Path(override).expanduser().resolve()
    result = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        capture_output=True, text=True, check=False,
    )
    if result.returncode == 0:
        return Path(result.stdout.strip()).resolve().parent / ".nstack"
    return Path.cwd() / ".nstack"
