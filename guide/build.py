"""Build guide/index.html from guide/content. Run: python3 guide/build.py"""
import hashlib, html, json, os, re, shlex, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "tester"))
import stages
from edges import EDGES
from speed import SPEED
from wire import Error, Simple, NIL, NIL_ARRAY, command, encode, human, show

esc = lambda s: html.escape(s, quote=False)


def inline(s):
    codes = []
    s = re.sub(r"`([^`]+)`", lambda m: codes.append(m.group(1)) or "\x00%d\x00" % (len(codes) - 1), s)
    s = esc(s)
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*([^*\s][^*]*?)\*(?![\w*])", r"<em>\1</em>", s)
    return re.sub("\x00(\\d+)\x00", lambda m: "<code>%s</code>" % esc(codes[int(m.group(1))]), s)


# ---------- wire examples ----------
def value(text):
    """Notation used in ```wire blocks: +OK  -ERR x  :1  "bulk"  nil  nil-array  [json, nested]"""
    if text == "nil":
        return NIL
    if text == "nil-array":
        return NIL_ARRAY
    if text[0] == "+":
        return Simple(text[1:].encode())
    if text[0] == "-":
        return Error(text[1:].encode())
    if text[0] == ":":
        return int(text[1:])

    def conv(x):
        if isinstance(x, list):
            return [conv(i) for i in x]
        if isinstance(x, str):
            if x == "\x01":
                return NIL_ARRAY
            if re.match(r"\+[A-Z]", x):
                return Simple(x[1:].encode())
            if re.match(r"-[A-Z]{3}", x):
                return Error(x[1:].encode())
            return x.encode()
        return x
    return conv(json.loads(re.sub(r"(?<=[\[,])nil-array", '"\\\\u0001"', text)))


def raw(b):
    return esc(show(b, 9999)[1:-1].replace('\\"', '"')).replace("\\r\\n", '<i>\\r\\n</i><wbr>')


def wire(text):
    rows, both = [], "master>" in text and "replica>" in text  # tint one side only when both send commands
    for line in text.splitlines():
        if line.startswith("#"):
            rows.append('<p class="beat">%s</p>' % inline(line[1:].strip()))
            continue
        m = re.match(r"([\w ]*?)([<>]) (.*)$", line)
        if not m:
            raise SystemExit("Cannot read wire line: " + line)
        who, way, body = m.groups()
        if way == ">":
            data, text_, kind = command(*shlex.split(body)), body, "reply" if both and who == "replica" else "sent"
        else:
            v = value(body)
            data, text_, kind = encode(v), human(v), "reply"
        if who in ("A", "B"):
            who = "client " + who
        name = who or ("client" if way == ">" else "server")
        side = "to " + name if way == "<" and who and who not in ("replica", "master") else name
        rows.append('<div class="msg %s"><span class="who">%s</span><pre class="say">%s</pre><code class="bytes">%s</code></div>' % (kind, esc(side), esc(text_), raw(data)))
    return '<div class="wire">%s</div>' % "".join(rows)


RUST = re.compile(r'(?P<c>//[^\n]*)|(?P<s>b?"(?:\\.|[^"\\])*")|(?P<k>\b(?:let|mut|loop|if|else|match|return|for|in|while|move|fn|struct|enum|impl|const|use|pub|as|true|false)\b)')


def code(lang, text):
    if lang == "wire":
        return wire(text)
    body = esc(text)
    if lang == "rust":
        out, last = [], 0
        for m in RUST.finditer(text):
            out += [esc(text[last:m.start()]), '<span class="%s">%s</span>' % (m.lastgroup, esc(m.group()))]
            last = m.end()
        body = "".join(out) + esc(text[last:])
    if lang == "sh":
        return '<div class="cmd"><pre><code>%s</code></pre><button type="button" data-copy="%s">Copy</button></div>' % (body, html.escape(text))
    return '<pre class="block %s"><code>%s</code></pre>' % (lang, body)


def md(text):
    out, lines, i = [], text.splitlines(), 0
    while i < len(lines):
        l = lines[i]
        if l.startswith("```"):
            j = lines.index("```", i + 1)
            out.append(code(l[3:].strip(), "\n".join(lines[i + 1:j])))
            i = j + 1
        elif l.startswith("#"):
            n = len(l) - len(l.lstrip("#"))
            out.append("<h%d>%s</h%d>" % (n, inline(l[n:].strip()), n))
            i += 1
        elif l.startswith("|"):
            j = i
            while j < len(lines) and lines[j].startswith("|"):
                j += 1
            rows = [[inline(c.strip()) for c in r.strip("|").split("|")] for r in lines[i:j]]
            out.append('<div class="scroll"><table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (
                "".join("<th>%s</th>" % c for c in rows[0]), "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % c for c in r) for r in rows[2:])))
            i = j
        elif re.match(r"(- |\d+\. )", l):
            tag, items, start = ("ul" if l[0] == "-" else "ol"), [], re.match(r"\d*", l).group()
            while i < len(lines) and re.match(r"(- |\d+\. )", lines[i]):
                items.append("<li>%s</li>" % inline(re.sub(r"^(- |\d+\. )", "", lines[i])))
                i += 1
            out.append("<%s%s>%s</%s>" % (tag, ' start="%s"' % start if tag == "ol" else "", "".join(items), tag))
        elif l.startswith("<!--encoder-->"):
            out.append('<div class="encoder"><label for="enc">Command</label><input id="enc" value="SET greeting &quot;hello world&quot;" spellcheck="false" autocomplete="off"><output id="enc-out" for="enc" class="bytes"></output></div>')
            i += 1
        elif not l.strip():
            i += 1
        else:
            j = i
            while j < len(lines) and lines[j].strip() and not re.match(r"(```|#|\||- |\d+\. |<!--)", lines[j]):
                j += 1
            out.append("<p>%s</p>" % inline(" ".join(lines[i:j])))
            i = j
    return "\n".join(out)


def split(body):
    """Body, checks and hints of a stage."""
    parts = re.split(r"^### (What the test checks|Hints)\n", body, flags=re.M)
    got = dict(zip(parts[1::2], parts[2::2]))
    return parts[0], got["What the test checks"], got.get("Hints", "")


def extra(slug):
    """Edge cases and speed checks, listed from the tester itself, so that the page always matches it."""
    out = ""
    for name, table in (("Edge cases", EDGES), ("Speed", SPEED)):
        if slug in table:
            out += "<h3>%s</h3>\n%s\n" % (name, md("\n".join("- " + title for title, *_ in table[slug])))
    return out


def main():
    sections = stages.load()
    flat = [s for sec in sections for s in sec["stages"]]
    nav, cells, pages = [], [], []
    for sec in sections:
        links = "".join('<li><a href="#%s" data-slug="%s"><span class="mark"></span><span class="n">%d</span><span class="t">%s</span></a></li>' % (s["slug"], s["slug"], s["n"], esc(s["title"])) for s in sec["stages"])
        nav.append('<details class="sec" data-sec="%s"><summary><span>%s</span><span class="count"></span></summary><ol>%s</ol></details>' % (sec["key"], esc(sec["title"]), links))
        cells.append('<div class="row"><a class="name" href="#%s">%s</a><div class="cells">%s</div></div>' % (sec["stages"][0]["slug"], esc(sec["title"]), "".join(
            '<a href="#%s" data-slug="%s" title="%d. %s" aria-label="%d. %s"></a>' % (s["slug"], s["slug"], s["n"], html.escape(s["title"]), s["n"], html.escape(s["title"])) for s in sec["stages"])))
    for i, s in enumerate(flat):
        sec = next(x for x in sections if x["key"] == s["section"])
        body, checks, hints = split(s["body"])
        first = s is sec["stages"][0]
        prev, nxt = flat[i - 1] if i else None, flat[i + 1] if i + 1 < len(flat) else None
        pages.append("""<article id="%s" data-n="%d" hidden>
<p class="where">%s, stage %d of %d. %s.</p>
<h1 tabindex="-1">%s</h1>
%s<div class="result" hidden></div>
%s
<h2>What the test checks</h2>
%s
%s<h2>Test it</h2>
<div class="cmd"><pre><code>./stage test %d</code></pre><button type="button" data-copy="./stage test %d">Copy</button></div>
<p>This tests every earlier stage too, because a change can break something that worked. When all of them pass, commit with <code>./stage submit %d</code>.</p>
<nav class="step" aria-label="Stages">%s%s</nav>
</article>""" % (s["slug"], s["n"], esc(sec["title"]), sec["stages"].index(s) + 1, len(sec["stages"]), esc(s["level"]), esc(s["title"]),
                 '<section class="intro"><h2>About this section</h2>%s</section>\n' % md(sec["intro"]) if first else "", md(body), md(checks) + extra(s["slug"]),
                 '<details class="hints"><summary>Hints</summary><div>%s</div></details>\n' % md(hints) if hints.strip() else "", s["n"], s["n"], s["n"],
                 '<a href="#%s"><small>Previous</small>%s</a>' % (prev["slug"], esc(prev["title"])) if prev else '<a href="#start"><small>Previous</small>Start here</a>',
                 '<a class="next" href="#%s"><small>Next</small>%s</a>' % (nxt["slug"], esc(nxt["title"])) if nxt else ""))
    with open(os.path.join(HERE, "content", "start.md"), encoding="utf-8") as f:
        start = md(f.read())
    with open(os.path.join(HERE, "template.html"), encoding="utf-8") as f:
        page = f.read()
    for key, val in {"NAV": "".join(nav), "MAP": "".join(cells), "START": start, "PAGES": "\n".join(pages), "TOTAL": str(len(flat))}.items():
        page = page.replace("{{%s}}" % key, val)
    number = hashlib.sha1(page.encode()).hexdigest()[:10]  # tells an open tab that there is a newer page
    page = page.replace("{{PAGE}}", number)
    with open(os.path.join(HERE, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    progress = os.path.join(HERE, "progress.js")
    if os.path.exists(progress):
        with open(progress, encoding="utf-8") as f:
            data = json.loads(f.read().partition("=")[2].strip().rstrip(";"))
        with open(progress, "w", encoding="utf-8") as f:
            f.write("window.PROGRESS = " + json.dumps(dict(data, page=number)) + ";\n")
    print("Wrote guide/index.html: %d stages, %d KB" % (len(flat), len(page.encode()) // 1024))


if __name__ == "__main__":
    main()
