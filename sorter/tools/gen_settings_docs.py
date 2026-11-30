"""Write docs/guide/settings.md from the settings each plugin declares (run from sorter/: python3 tools/gen_settings_docs.py)."""
import os
import sys
from pathlib import Path

os.environ.setdefault("PLUGIN_DIR", "/config/plugins")
sys.path.insert(0, str(Path(__file__).parents[1]))
from app import plugins, settings  # noqa: E402

regs = []
for name in plugins.BUILTIN:
    import importlib
    regs += plugins._collect(importlib.import_module(f"app.plugins.{name}"), name)

out = ["---", "title: Settings reference", "nav_order: 10", "---", "", "# Settings reference", "",
       "Every part of mediasorter has its own settings file. The sorter creates each one on first start, with",
       "every setting listed and explained; values you already had in docker-compose are copied in. Edit a file",
       "by hand or use **Settings** in the web UI: saved changes apply without a restart (except where noted).",
       "", "A line that is commented out uses the default shown. Delete a value (or click *Use the default*) to",
       "go back to it.", "",
       "| File | What it covers |", "|---|---|"]
units = settings._units(regs)
for u in units:
    f = "/config/" + (f"{u['name']}.yaml" if u["kind"] == "section" else f"plugins/{u['name']}/settings.yaml")
    out.append(f"| `{f}` | [{u['label']}](#{u['name']}) |")
out.append("")
for u in units:
    f = "/config/" + (f"{u['name']}.yaml" if u["kind"] == "section" else f"plugins/{u['name']}/settings.yaml")
    out += [f'<a id="{u["name"]}"></a>', f"## {u['label']}", "", f"`{f}`", ""]
    if u["description"]:
        out += [u["description"], ""]
    out += ["| Setting | Default | What it does |", "|---|---|---|"]
    for s in u["schema"]:
        d = s.default
        if isinstance(d, list):
            d = ", ".join(d) or "(none)"
        if d in ("", None):
            d = "(empty)"
        note = s.help.replace("\n", " ").replace("|", "\\|")
        if s.choices:
            note += f" One of: {', '.join(s.choices)}."
        if s.restart:
            note += " **Needs a restart.**"
        if s.env_name:
            note += f" <br><sub>was `{s.env_name}`</sub>"
        out.append(f"| `{s.key}` | `{d}` | {note} |")
    out.append("")
target = Path(__file__).parents[2] / "docs" / "guide" / "settings.md"
target.write_text("\n".join(out))
print("wrote", target)
