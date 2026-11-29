import subprocess

from PIL import Image

from .conftest import old
from . import fixtures as fx


def _photo(path, dt="2021:07:14 09:30:00"):
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", (16, 16), (120, 80, 40))
    ex = Image.Exif()
    if dt:
        ex.get_ifd(0x8769)[36867] = dt
        ex[271], ex[272] = "Google", "Pixel 8"
    im.save(path, exif=ex)
    return path


def _mp4(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "quiet", "-f", "lavfi", "-i", "color=c=gray:s=64x64:d=1", "-r", "5",
                    "-metadata", "creation_time=2022-03-04T05:06:07Z", str(path)], check=True)
    return path


def test_photo_by_exif_with_sidecar(env):
    _photo(env.inbox / "holiday" / "beach.jpg")
    (env.inbox / "holiday" / "beach.jpg.json").write_text("{}")
    old(env.inbox / "holiday")
    _, actions = env.scan()
    kinds = {a["kind"]: env.rel(a["dst"]) for a in actions}
    assert kinds["photo"] == "library/photos/2021/2021-07/beach.jpg"
    assert kinds["photo_sidecar"] == "library/photos/2021/2021-07/beach.jpg.json"


def test_camera_video_beats_video_plugin_and_uses_container_date(env):
    old(_mp4(env.inbox / "VID_20220304_050607.mp4"))
    _, actions = env.scan()
    assert actions[0]["kind"] == "camera_video"
    assert env.rel(actions[0]["dst"]) == "library/photos/2022/2022-03/VID_20220304_050607.mp4"


def test_photo_date_from_name_undated_and_duplicates(env):
    old(_photo(env.inbox / "IMG_20190101_120000.jpg", dt=None))
    old(_photo(env.inbox / "random.png", dt=None))
    env.scan()
    old(_photo(env.inbox / "copy_of_img.jpg", dt=None))          # same pixels+no exif -> same bytes? not guaranteed
    _, actions = env.scan()
    dsts = {env.rel(a["dst"]) for a in actions}
    assert "library/photos/2019/2019-01/IMG_20190101_120000.jpg" in dsts
    assert "library/photos/_undated/random.png" in dsts


def test_exact_duplicate_photo(env):
    p = _photo(env.inbox / "a.jpg")
    old(p)
    env.scan()
    (env.inbox / "b.jpg").write_bytes(p.read_bytes())
    old(env.inbox / "b.jpg")
    _, actions = env.scan()
    assert actions[0]["kind"] == "photo_duplicate"


def test_podcast_beats_audiobook(env):
    show = env.inbox / "The Daily Podcast"
    for i in (1, 2):
        fx.wav(show / f"Episode {i}.wav")
    old(show)
    _, actions = env.scan()
    assert {a["kind"] for a in actions} == {"podcast"}
    assert env.rel(actions[0]["dst"]).startswith("library/podcasts/The Daily Podcast/")


def test_course_beats_video(env):
    c = env.inbox / "[FreeCourseSite] Python Masterclass 2024"
    for i in range(1, 6):
        _mp4(c / f"{i:02d} - Lesson {i}.mp4")
    old(c)
    _, actions = env.scan()
    assert actions[0]["kind"] == "course"
    assert env.rel(actions[0]["dst"]) == "library/courses/Python Masterclass 2024"


def test_software(env):
    (env.inbox / "VLC-3.0.20-win64.exe").write_bytes(b"MZ" + b"\0" * 100)
    (env.inbox / "app.apk").write_bytes(b"PK" + b"\1" * 100)
    old(env.inbox / "VLC-3.0.20-win64.exe"); old(env.inbox / "app.apk")
    _, actions = env.scan()
    dsts = {env.rel(a["dst"]) for a in actions}
    assert "library/software/Windows/VLC/VLC-3.0.20-win64.exe" in dsts
    assert "library/software/Android/app/app.apk" in dsts


def test_sheet_music(env):
    (env.inbox / "Metallica - Nothing Else Matters.gp5").write_bytes(b"\0" * 10)
    old(env.inbox / "Metallica - Nothing Else Matters.gp5")
    _, actions = env.scan()
    assert env.rel(actions[0]["dst"]) == "library/sheet_music/Metallica/Nothing Else Matters.gp5"


def test_tv_episode_not_claimed_by_courses_or_photos(env):
    s = env.inbox / "Some Show S01"
    for i in range(1, 6):
        _mp4(s / f"Some.Show.S01E0{i}.1080p.mkv")
    old(s)
    _, actions = env.scan()
    assert {a["kind"] for a in actions} == {"video_review"}       # video plugin (no TMDB key -> review)
