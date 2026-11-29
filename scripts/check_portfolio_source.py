#!/usr/bin/env python3
"""Read-only portfolio source checks; no database, credentials, or network."""
import ast
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
EXCLUDED_ROUTERS = {
    "agent_access", "automation", "discovery_review", "google_auth", "mail", "platform"
}


def exists(module):
    path = ROOT.joinpath(*module.split("."))
    return path.with_suffix(".py").is_file() or path.is_dir()


def main():
    errors = []
    unresolved = []
    files = sorted(BACKEND.rglob("*.py"))
    for path in files:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (SyntaxError, UnicodeError) as exc:
            errors.append(str(exc))
            continue
        if not path.is_relative_to(BACKEND / "app"):
            continue
        for node in ast.walk(tree):
            names = (
                [node.module] if isinstance(node, ast.ImportFrom) and node.level == 0
                else [alias.name for alias in node.names] if isinstance(node, ast.Import)
                else []
            )
            for module in names:
                if module and module.startswith("backend.") and not exists(module):
                    unresolved.append(f"{path.relative_to(ROOT)}:{node.lineno}: {module}")
    entry = BACKEND / "app" / "main.py"
    if not entry.is_file():
        errors.append("Missing backend entrypoint")
    else:
        tree = ast.parse(entry.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module.startswith("backend.app.api.") and node.module.rsplit(".", 1)[-1] in EXCLUDED_ROUTERS:
                    errors.append(f"Live integration imported by public entrypoint: {node.module}")
    migrations = sorted((BACKEND / "alembic" / "versions").glob("*.py"))
    revisions = {}
    for path in migrations:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        values = {}
        for node in tree.body:
            if isinstance(node, ast.Assign):
                targets = [target.id for target in node.targets if isinstance(target, ast.Name)]
                value = node.value
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                targets, value = [node.target.id], node.value
            else:
                continue
            for name in targets:
                if name in {"revision", "down_revision"}:
                    try:
                        values[name] = ast.literal_eval(value)
                    except (ValueError, TypeError):
                        errors.append(f"Nonliteral {name}: {path.name}")
        revision = values.get("revision")
        if not revision or revision in revisions:
            errors.append(f"Missing or duplicate migration revision: {path.name}")
            continue
        if "down_revision" not in values:
            errors.append(f"Missing migration parent declaration: {path.name}")
        parent = values.get("down_revision")
        revisions[revision] = (parent,) if isinstance(parent, str) else tuple(parent or ())
    for revision, parents in revisions.items():
        for parent in parents:
            if parent not in revisions:
                errors.append(f"Migration {revision} references missing parent {parent}")
    visiting, visited = set(), set()
    def visit(revision):
        if revision in visiting:
            errors.append(f"Migration cycle at {revision}")
            return
        if revision in visited or revision not in revisions:
            return
        visiting.add(revision)
        for parent in revisions[revision]:
            visit(parent)
        visiting.remove(revision)
        visited.add(revision)
    for revision in revisions:
        visit(revision)
    roots = [r for r, parents in revisions.items() if not parents]
    heads = set(revisions) - {p for parents in revisions.values() for p in parents}
    if len(roots) != 1 or len(heads) != 1:
        errors.append(f"Expected a single migration root and head; got {len(roots)} and {len(heads)}")
    print(f"Python files parsed: {len(files)}")
    print(f"Migration revisions: {len(revisions)}; roots: {len(roots)}; heads: {len(heads)}")
    for item in sorted(set(unresolved)):
        print(f"UNRESOLVED: {item}")
    for item in errors:
        print(f"ERROR: {item}")
    print(f"Unresolved internal imports: {len(set(unresolved))}; other errors: {len(errors)}")
    return 1 if errors or unresolved else 0


if __name__ == "__main__":
    sys.exit(main())
