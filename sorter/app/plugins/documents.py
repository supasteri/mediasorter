"""Documents -> Paperless consume folder. Book-like PDFs are claimed first by the ebooks plugin."""
from .base import Context, Plugin, Unit
from ..settings import Setting, destination


class DocumentsPlugin(Plugin):
    name = "documents"
    module = "documents"
    label = "Documents"
    SETTINGS = []
    priority = 30

    def match(self, unit: Unit) -> float:
        return 0.5 if unit.kind == "document" else 0.0

    def handle(self, unit: Unit, ctx: Context) -> None:
        for f in unit.files_of("document"):
            ctx.place(f, ctx.staging / "paperless" / ctx.clean(f.name), "document")


PLUGINS = [DocumentsPlugin()]
