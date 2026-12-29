"""Puts the public page together: web/index.html, its recording, and the app's own screens. Nothing in it needs a server.

    python scripts/build_page.py OUT && python -m http.server 8080 -d OUT

Publishing runs this too (.github/workflows/pages.yml)."""
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FONTS = ("anek-latin.woff2", "OFL.txt")           # the recording is in English letters, so no other script is needed


def scripts(app: Path, first: str = "app.js") -> set[str]:
    """The first script and everything it uses."""
    found, todo = set(), [first]
    while todo:
        name = todo.pop()
        if name not in found:
            found.add(name)
            todo += re.findall(r"""["']\./([\w-]+\.js)["']""", (app / name).read_text())
    return found


def build(out: Path) -> None:
    app = ROOT / "app"
    if out.exists() and any(out.iterdir()) and not (out / "replays" / "latest").exists():
        raise SystemExit(f"{out} has other files in it.")
    shutil.rmtree(out, ignore_errors=True)
    (out / "app" / "fonts").mkdir(parents=True)
    shutil.copy(ROOT / "web" / "index.html", out)
    shutil.copy(ROOT / "web" / "demo.mp4", out)
    shutil.copy(ROOT / "docs" / "bargain.png", out / "card.png")          # the picture shown when the link is shared
    shutil.copy(ROOT / "web" / "404.html", out)
    shutil.copy(ROOT / "web" / "bulbul-telugu.mp3", out)                 # the clip in our feedback to Sarvam
    shutil.copytree(ROOT / "web" / "replays" / "latest", out / "replays" / "latest")
    for name in (*scripts(app), "style.css", "icon.svg", *(f"fonts/{f}" for f in FONTS)):
        shutil.copy(app / name, out / "app" / name)
    words = json.loads((app / "words.json").read_text())
    (out / "app" / "words.json").write_text(json.dumps({k: w if isinstance(w, str) else w[1] for k, w in words.items()}, ensure_ascii=False))       # as on a server open to everyone


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    build(Path(sys.argv[1]))
