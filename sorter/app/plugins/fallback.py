"""Last resort: anything nobody claimed goes to library/_review/<kind>/."""
from .base import Context, Plugin, Unit


class FallbackPlugin(Plugin):
    name = "fallback"
    module = None
    priority = 0

    def match(self, unit: Unit) -> float:
        return 0.01

    def handle(self, unit: Unit, ctx: Context) -> None:
        ctx.to_review(unit.path, unit.kind)


PLUGINS = [FallbackPlugin()]
