"""Detección de tecnologías por archivos marcadores (soporta monorepos hasta 2 niveles)."""
import fnmatch
import os

SKIP_DIRS = {"node_modules", "vendor", "target", "build", "dist", "bin", "obj", "venv", "__pycache__"}


def detect_stacks(repo_dir, policy, max_depth=2):
    stacks_cfg = policy.get("stacks", {})
    found = []
    for root, dirs, files in os.walk(repo_dir):
        rel = os.path.relpath(root, repo_dir)
        depth = 0 if rel == "." else rel.count(os.sep) + 1
        if depth < max_depth:
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        else:
            dirs[:] = []
        for name, cfg in stacks_cfg.items():
            if any(fnmatch.filter(files, marker) for marker in cfg.get("markers", [])):
                found.append({"stack": name, "dir": rel.replace(os.sep, "/")})
    # Un stack puede reemplazar a otro en el mismo directorio (ej. angular reemplaza a node).
    replaced = {(r, f["dir"]) for f in found for r in stacks_cfg.get(f["stack"], {}).get("replaces", [])}
    found = [f for f in found if (f["stack"], f["dir"]) not in replaced]
    # Para cada stack se conserva solo el directorio más alto de cada rama (módulos anidados = mismo build).
    found.sort(key=lambda f: (-1 if f["dir"] == "." else f["dir"].count("/"), f["dir"]))
    result = []
    for item in found:
        nested = any(
            r["stack"] == item["stack"]
            and (r["dir"] == "." or item["dir"] == r["dir"] or item["dir"].startswith(r["dir"] + "/"))
            for r in result
        )
        if not nested:
            result.append(item)
    return result


def resolve_stacks(repo_dir, policy):
    explicit = (policy.get("project") or {}).get("stacks") or []
    stacks = [dict(s) for s in explicit] if explicit else detect_stacks(repo_dir, policy)
    ignore = set((policy.get("project") or {}).get("ignore_stacks") or [])
    return [s for s in stacks if s["stack"] not in ignore and s["stack"] in policy.get("stacks", {})]
