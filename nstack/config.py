import copy
import tomllib
from pathlib import Path

from .paths import repo_root, state_root


def merge(base, change):
    result = copy.deepcopy(base)
    for key, value in change.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge(result[key], value)
        else:
            result[key] = value
    return result


def _validate_keys(value, template, prefix=""):
    for key, item in value.items():
        path = f"{prefix}.{key}" if prefix else key
        if key not in template:
            raise ValueError(f"Unknown config key: {path}")
        expected = template[key]
        if isinstance(expected, dict):
            if not isinstance(item, dict):
                raise ValueError(f"Expected table: {path}")
            _validate_keys(item, expected, path)
        elif not isinstance(item, type(expected)):
            raise ValueError(f"Invalid config type: {path}")


def load(profile=None, root=None):
    base = tomllib.loads((repo_root() / "config/default.toml").read_text())
    chosen = profile or base["profile"]
    if chosen not in ("minimal", "product", "engineering", "research", "autonomous"):
        raise ValueError(f"Unknown profile: {chosen}")
    overlay = tomllib.loads((repo_root() / f"config/profiles/{chosen}.toml").read_text())
    _validate_keys(overlay, base)
    for unsafe in ("auto_push", "auto_merge", "auto_deploy"):
        if overlay.get("execution", {}).get(unsafe, False):
            raise ValueError(f"Profile may not enable execution.{unsafe}")
    result = merge(base, overlay)
    project = Path(root or state_root()) / "config.toml"
    if project.exists():
        project_values = tomllib.loads(project.read_text())
        _validate_keys(project_values, base)
        result = merge(result, project_values)
    result["profile"] = chosen
    return result
