import zipfile
from collections import Counter
from pathlib import Path

from .fsops import iter_files

VIDEO = {".mkv", ".mp4", ".avi", ".mov", ".m4v", ".wmv", ".ts", ".m2ts", ".webm", ".mpg", ".mpeg", ".flv", ".vob"}
AUDIO = {".mp3", ".flac", ".m4a", ".ogg", ".opus", ".wav", ".aac", ".wma", ".ape", ".aiff", ".alac"}
AUDIOBOOK = {".m4b", ".aa", ".aax"}
IMAGE = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif", ".avif", ".bmp", ".tiff", ".tif",
         ".jxl"}
RAW = {".dng", ".cr2", ".cr3", ".nef", ".nrw", ".arw", ".srf", ".sr2", ".raf", ".orf", ".rw2", ".pef", ".srw",
       ".3fr", ".iiq", ".x3f"}
SOFTWARE = {".exe", ".msi", ".msix", ".msixbundle", ".appx", ".dmg", ".pkg", ".deb", ".rpm", ".apk", ".xapk",
            ".apks", ".appimage", ".flatpak", ".snap", ".iso", ".img"}
SHEET = {".mxl", ".musicxml", ".mscz", ".mscx", ".gp", ".gpx", ".gp3", ".gp4", ".gp5", ".tg", ".ptb", ".mid",
         ".midi", ".abc", ".ly"}
DOC = {".pdf", ".doc", ".docx", ".odt", ".rtf", ".xls", ".xlsx", ".ods", ".ppt", ".pptx", ".eml", ".txt"}
EBOOK = {".epub", ".mobi", ".azw3", ".azw", ".fb2", ".kfx", ".djvu", ".lit"}
COMIC = {".cbz", ".cbr", ".cb7", ".cbt"}
ROM = {
    ".nes", ".fds", ".sfc", ".smc", ".gb", ".gbc", ".gba", ".nds", ".3ds", ".cia", ".n64", ".z64", ".v64",
    ".sms", ".gg", ".md", ".gen", ".32x", ".pce", ".a26", ".a78", ".lnx", ".ws", ".wsc", ".ngp", ".ngc",
    ".chd", ".cue", ".gdi", ".cso", ".rvz", ".wbfs", ".gcm", ".xci", ".nsp", ".pbp", ".vb", ".min", ".col",
}
ARCHIVE = {".zip", ".7z", ".rar"}
SIDECAR = {".srt", ".ass", ".ssa", ".sub", ".idx", ".vtt", ".nfo", ".sfv", ".md5", ".nzb", ".url", ".xmp", ".aae",
           ".json", ".opml"}


def kind_of_file(p: Path) -> str:
    ext = p.suffix.lower()
    if ext in VIDEO:
        return "video"
    if ext in AUDIOBOOK:
        return "audiobook"
    if ext in AUDIO:
        return "audio"
    if ext in IMAGE or ext in RAW:
        return "image"
    if ext in SOFTWARE:
        return "software"
    if ext in SHEET:
        return "sheetmusic"
    if ext in EBOOK:
        return "ebook"
    if ext in COMIC:
        return "comic"
    if ext in ROM:
        return "rom"
    if ext in DOC:
        return "document"
    if ext in SIDECAR:
        return "sidecar"
    if ext == ".zip":
        try:
            with zipfile.ZipFile(p) as z:
                names = z.namelist()
            if any(Path(n).suffix.lower() in ROM for n in names):
                return "rom"
        except zipfile.BadZipFile:
            pass
    return "unknown"


def kind_of_unit(p: Path) -> str:
    """Dominant kind of a file or directory, weighted by size; sidecars/cover images ignored."""
    if p.is_file():
        return kind_of_file(p)
    weights = Counter()
    for f in iter_files(p):
        k = kind_of_file(f)
        if k == "sidecar":
            continue
        try:
            weights[k] += f.stat().st_size
        except FileNotFoundError:
            pass
    if not weights:
        return "unknown"
    # cover art inside an album/movie folder must not win
    if len(weights) > 1:
        weights.pop("image", None)
    return weights.most_common(1)[0][0]
