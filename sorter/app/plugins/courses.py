"""Video courses / tutorials -> library/courses/<Course name>/ (structure preserved).

A folder is a course when it holds >= 4 videos and most are numbered lessons ("01 - Intro.mp4",
"Lesson 3", "Module 2/..."), or when its path names a course platform/keyword. Claims before the
video plugin so lessons aren't sent to TMDB one by one."""
from __future__ import annotations

import re

from ..detect import VIDEO
from .base import Context, Plugin, Unit
from ..settings import Setting, destination

NUMBERED = re.compile(r"^\s*(\d{1,3}|lesson\s*\d+|lecture\s*\d+|module\s*\d+|part\s*\d+|chapter\s*\d+)\b", re.I)
KEYWORDS = re.compile(r"\b(course|tutorial|masterclass|udemy|coursera|pluralsight|skillshare|linkedin learning|"
                      r"lynda|bootcamp|workshop|lessons?|lectures?)\b", re.I)
NOISE = re.compile(r"\[[^\]]*\]|\((?:[^)]*(?:udemy|freecourse|tutsnode|downloadly)[^)]*)\)|"
                   r"\b(?:freecoursesite|tutsnode|downloadly|getfreecourses)\b", re.I)


def course_name(name: str) -> str:
    s = NOISE.sub(" ", name)
    s = re.sub(r"[_.]+", " ", s)
    return " ".join(s.split()).strip(" -") or name


class CoursesPlugin(Plugin):
    name = "courses"
    module = "courses"
    label = "Courses"
    SETTINGS = [destination("courses", "Courses")]
    priority = 55

    def match(self, unit: Unit) -> float:
        if not unit.path.is_dir():
            return 0.0
        vids = [f for f in unit.files if f.suffix.lower() in VIDEO]
        if len(vids) < 4:
            return 0.0
        numbered = sum(bool(NUMBERED.match(f.stem)) or bool(NUMBERED.match(f.parent.name)) for f in vids)
        if KEYWORDS.search(unit.path.name) and numbered / len(vids) >= 0.3:
            return 0.9
        return 0.85 if numbered / len(vids) >= 0.7 else 0.0

    def handle(self, unit: Unit, ctx: Context) -> None:
        name = course_name(unit.path.name)
        ctx.place(unit.path, ctx.lib / "courses" / ctx.clean(name), "course",
                  {"videos": sum(f.suffix.lower() in VIDEO for f in unit.files)})


PLUGINS = [CoursesPlugin()]
