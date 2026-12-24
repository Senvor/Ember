"""Point ytdlp.json at a yt-dlp release, with the checksums PyPI lists.

    python scripts/bump_ytdlp.py              newest release
    python scripts/bump_ytdlp.py 2026.12.12   that one

Try it first (update.bat, then play a few songs). Once ytdlp.json is on main,
installed copies of Ember fetch that yt-dlp and use it from their next start.
"""
import json
import os
import re
import sys
import urllib.request

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ytdlp.json")


def pypi(name, version=None):
    url = f"https://pypi.org/pypi/{name}/{version + '/' if version else ''}json"
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.load(r)


def wheel(info):
    f = next(u for u in info["urls"] if u["filename"].endswith("-none-any.whl"))
    return {"url": f["url"], "sha256": f["digests"]["sha256"]}


def main():
    y = pypi("yt-dlp", sys.argv[1] if len(sys.argv) > 1 else None)
    # yt-dlp only accepts the exact yt-dlp-ejs it asks for
    ejs = next(m.group(1) for m in (re.match(r"yt-dlp-ejs==([\w.]+)", r)
                                    for r in y["info"]["requires_dist"]) if m)
    data = {"version": y["info"]["version"], "files": [wheel(y), wheel(pypi("yt-dlp-ejs", ejs))]}
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    print(f"ytdlp.json: yt-dlp {data['version']}, yt-dlp-ejs {ejs}")


if __name__ == "__main__":
    main()
