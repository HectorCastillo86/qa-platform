"""Lectura del diff contra la rama base: líneas agregadas y eliminadas por archivo."""
import re
import subprocess

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def parse(diff_text):
    """Devuelve {archivo: {"added": {líneas nuevas}, "removed": [textos], "added_text": [textos]}}."""
    files, current, new_line = {}, None, 0
    for raw in diff_text.splitlines():
        if raw.startswith("+++ "):
            path = raw[4:]
            current = None if path == "/dev/null" else files.setdefault(
                path[2:] if path.startswith("b/") else path, {"added": set(), "removed": [], "added_text": []})
        elif raw.startswith("--- "):
            continue
        elif raw.startswith("@@"):
            m = HUNK.match(raw)
            new_line = int(m.group(3)) if m else 0
        elif current is not None and raw.startswith("+"):
            current["added"].add(new_line)
            current["added_text"].append(raw[1:])
            new_line += 1
        elif current is not None and raw.startswith("-"):
            current["removed"].append(raw[1:])
        elif current is not None and not raw.startswith("\\"):
            new_line += 1
    return files


def changes(ref):
    """Diff de ref...HEAD sin contexto. None si no hay referencia o git falla."""
    if not ref:
        return None
    proc = subprocess.run(["git", "diff", "-U0", "--no-color", "--no-ext-diff", f"{ref}...HEAD"],
                          capture_output=True, text=True, errors="replace")
    if proc.returncode != 0:
        return None
    return parse(proc.stdout)
