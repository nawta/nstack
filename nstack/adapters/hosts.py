from pathlib import Path

HOSTS = {
    "claude": {"user_skill_dir": ".claude/skills", "project_skill_dir": ".claude/skills", "invocation_prefix": "/", "has_skill_tool": True, "subagent_syntax": "Agent tool",
               "skill_search": {"user": [".claude/skills"], "project": [".claude/skills"]}, "plugin_cache": ".claude/plugins/cache"},
    "codex": {"user_skill_dir": ".codex/skills", "project_skill_dir": ".agents/skills", "invocation_prefix": "$", "has_skill_tool": False, "subagent_syntax": "spawn_agent with fork_turns none, then wait_agent",
              "skill_search": {"user": [".agents/skills", ".codex/skills"], "project": [".agents/skills", ".codex/skills"]}, "plugin_cache": ".codex/plugins/cache"},
    "cursor": {"user_skill_dir": ".cursor/skills", "project_skill_dir": ".cursor/skills", "invocation_prefix": "/", "has_skill_tool": True, "subagent_syntax": "Task",
               "skill_search": {"user": [".cursor/skills", ".agents/skills"], "project": [".cursor/skills", ".agents/skills"]}, "plugin_cache": None},
}


def render_invoke(skill_entry, host, paths=None):
    if host not in HOSTS:
        raise ValueError(f"Unknown host: {host}")
    value = skill_entry["invoke"].get(host)
    if value is None:
        return None
    paths = paths or {}
    entry_path = paths.get(skill_entry["id"], f"<installed {skill_entry['upstream_path']}>")
    skill = HOSTS[host]["invocation_prefix"] + skill_entry.get("upstream", "")
    return value.format(poteto_mode_path=paths.get("poteto_mode", "<installed pstack poteto-mode/SKILL.md>"), playbook_path=entry_path, entry_path=entry_path, skill=paths.get(f"skill:{skill_entry.get('upstream')}", skill))


def skill_dir(host, scope, home, project_dir=None):
    base = Path(home) if scope == "user" else Path(project_dir)
    if scope == "project" and project_dir is None:
        raise ValueError("Project scope requires --project-dir")
    return base / HOSTS[host]["user_skill_dir" if scope == "user" else "project_skill_dir"]
