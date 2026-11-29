"""Action Factory: instala el pipeline de certificación en un repositorio."""
import glob
import json
import os

from . import PLATFORM_DIR
from .detect import resolve_stacks
from .policy import load

TEMPLATES = os.path.join(PLATFORM_DIR, "templates")


def _render(src, dst, mapping, force):
    if os.path.exists(dst) and not force:
        print(f"Se conserva {dst} (ya existe; use --force para reemplazarlo)")
        return False
    with open(src, encoding="utf-8") as fh:
        text = fh.read()
    for key, value in mapping.items():
        text = text.replace(key, value)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "w", encoding="utf-8") as fh:
        fh.write(text)
    return True


def init(repo_dir, org, ref, agents=False, force=False):
    policy = load(repo_dir)
    stacks = resolve_stacks(repo_dir, policy)
    detected = "\n".join(f"#   - {s['stack']} en {s['dir']}" for s in stacks) or "#   (ninguno: defina project.stacks)"
    mapping = {"__ORG__": org, "__REF__": ref, "__STACKS__": detected}
    plan = [
        ("qa.yml", ".github/workflows/qa.yml"),
        ("qa-jira-relay.yml", ".github/workflows/qa-jira-relay.yml"),
        ("policy.yml", ".qa/policy.yml"),
    ]
    if agents:
        for path in sorted(glob.glob(os.path.join(TEMPLATES, "agentes", "*.md"))):
            plan.append((os.path.join("agentes", os.path.basename(path)),
                         os.path.join(".github", "workflows", os.path.basename(path))))
    written = []
    for src, dst in plan:
        if _render(os.path.join(TEMPLATES, src), os.path.join(repo_dir, dst), mapping, force):
            written.append(dst)
    if ".qa/policy.yml" in written:
        # Agrega la guía específica de cada tecnología detectada.
        with open(os.path.join(repo_dir, ".qa", "policy.yml"), "a", encoding="utf-8") as out:
            for name in dict.fromkeys(s["stack"] for s in stacks):
                snippet = os.path.join(TEMPLATES, "policy-snippets", f"{name}.yml")
                if os.path.exists(snippet):
                    with open(snippet, encoding="utf-8") as fh:
                        out.write(fh.read())
    print(json.dumps({"stacks": stacks, "written": written}, ensure_ascii=False, indent=2))
    return 0
