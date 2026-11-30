"""Comics (cbz/cbr/cb7/cbt) -> library/comics/<Series>/<file>. Point Kavita or Komga at library/comics."""
import re

from .base import Context, Plugin, Unit
from ..settings import Setting, destination

_ISSUE = re.compile(r"^(?P<series>.+?)\s*(?:#|v\d+\s*#?|\s)(?P<num>\d{1,4})(?:\D|$)")


class ComicsPlugin(Plugin):
    name = "comics"
    module = "comics"
    label = "Comics"
    SETTINGS = [destination("comics", "Comics")]
    priority = 50

    def match(self, unit: Unit) -> float:
        return 0.8 if unit.kind == "comic" else 0.0

    def handle(self, unit: Unit, ctx: Context) -> None:
        if unit.path.is_dir():
            ctx.place(unit.path, ctx.lib / "comics" / ctx.clean(unit.path.name), "comic")
            return
        m = _ISSUE.match(unit.path.stem.replace("_", " "))
        series = ctx.clean(m["series"]) if m else "_unsorted"
        ctx.place(unit.path, ctx.lib / "comics" / series / ctx.clean(unit.path.name), "comic")


PLUGINS = [ComicsPlugin()]
