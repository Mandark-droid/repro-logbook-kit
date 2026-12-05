"""Install the film pipeline for Claude Code: copies the skill and the agent into a .claude folder.

    python install.py              install for this user (~/.claude), so every project sees it
    python install.py <project>    install into <project>/.claude instead

Re-run after pulling a new version; it replaces the installed copy.
A user-level install is seen by every session that loads user settings. A session started with
`--setting-sources project` does not see it; install into that project if it should.
"""
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    base = (Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.home()) / ".claude"
    skill = base / "skills" / "explainer-film"
    if skill.exists():
        shutil.rmtree(skill)
    shutil.copytree(HERE / "skills" / "explainer-film", skill, ignore=shutil.ignore_patterns("__pycache__"))
    agents = base / "agents"
    agents.mkdir(parents=True, exist_ok=True)
    shutil.copy(HERE / "agents" / "film-director.md", agents / "film-director.md")
    print("installed skill:", skill)
    print("installed agent:", agents / "film-director.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
