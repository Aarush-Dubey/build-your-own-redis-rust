"""The stage list, read from the headings in guide/content/*.md."""
import glob, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONTENT = os.path.join(ROOT, "guide", "content")


def load():
    """Return sections: {key, title, intro, stages: [{n, slug, title, level, body}]}"""
    sections, n = [], 0
    for path in sorted(glob.glob(os.path.join(CONTENT, "[0-9][0-9]-*.md"))):
        with open(path, encoding="utf-8") as f:
            text = f.read()
        head, *parts = re.split(r"^## (?=\w{3} \|)", text, flags=re.M)
        title, _, intro = head.strip().partition("\n")
        sec = {"key": os.path.basename(path)[3:-3], "title": title.lstrip("# ").strip(), "intro": intro.strip(), "stages": []}
        for part in parts:
            line, _, body = part.partition("\n")
            slug, name, level = (x.strip() for x in line.split("|"))
            n += 1
            sec["stages"].append({"n": n, "slug": slug, "title": name, "level": level, "body": body.strip(), "section": sec["key"]})
        sections.append(sec)
    return sections
