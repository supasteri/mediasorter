import re

_CAND = re.compile(r"(?:ISBN(?:-1[03])?:?\s*)?((?:97[89][\s-]?)?(?:\d[\s-]?){9}[\dXx])")


def _digits(s: str) -> str:
    return re.sub(r"[^0-9Xx]", "", s).upper()


def valid10(s: str) -> bool:
    if len(s) != 10 or not s[:9].isdigit() or not (s[9].isdigit() or s[9] == "X"):
        return False
    total = sum((10 - i) * int(c) for i, c in enumerate(s[:9])) + (10 if s[9] == "X" else int(s[9]))
    return total % 11 == 0


def valid13(s: str) -> bool:
    if len(s) != 13 or not s.isdigit() or not s.startswith(("978", "979")):
        return False
    total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(s[:12]))
    return (10 - total % 10) % 10 == int(s[12])


def to13(s: str) -> str:
    if len(s) == 13:
        return s
    core = "978" + s[:9]
    total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(core))
    return core + str((10 - total % 10) % 10)


def normalise(s: str | None) -> str | None:
    if not s:
        return None
    d = _digits(s)
    if valid13(d):
        return d
    if valid10(d):
        return to13(d)
    return None


def find(text: str) -> list[str]:
    """All valid ISBNs in text, normalised to ISBN-13, in order, de-duplicated."""
    out = []
    for m in _CAND.finditer(text or ""):
        n = normalise(m.group(1))
        if n and n not in out:
            out.append(n)
    return out
