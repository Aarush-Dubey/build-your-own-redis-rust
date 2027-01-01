"""./stage - read, test and commit one stage at a time. Nothing here uses the network."""
import json, os, re, shlex, socket, subprocess, sys, tempfile, time
try:
    import fcntl
except ImportError:  # Windows
    fcntl = None

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stages as stages_mod
from checks import CHECKS
from edges import EDGES
from explain import explain
from speed import SPEED
from wire import Busy, Conn, Env, Error, Fail, human

ROOT = stages_mod.ROOT
SECTIONS = stages_mod.load()
STAGES = [s for sec in SECTIONS for s in sec["stages"]]
PROGRESS = os.path.join(ROOT, "guide", "progress.js")
COLOR = sys.stdout.isatty() and "NO_COLOR" not in os.environ

FOREVER = 10 ** 7  # seconds; macOS refuses much larger select() timeouts

HELP = """Usage: ./stage <command>

  guide            open the guide in your browser
  status           show your progress
  test             test the current stage and every stage before it
  test 12          test stage 12 and every stage before it (also: test lists, test all)
                   --only        just that stage, without the ones before it
                   --skip-speed  leave out the speed checks
  submit           run the tests, then commit the current stage to git (never pushes)
  submit 12        the same, up to stage 12 of its section
  run [flags]      build and start your server
  cli [command]    talk to your server, e.g. ./stage cli SET foo bar
                   (-p <port> first for another port)
"""


def paint(code, text):
    return "\033[%sm%s\033[0m" % (code, text) if COLOR else text


red, green, dim, bold = (lambda c: lambda t: paint(c, t))("31"), (lambda c: lambda t: paint(c, t))("32"), (lambda c: lambda t: paint(c, t))("2"), (lambda c: lambda t: paint(c, t))("1")


def git(*args):
    return subprocess.run(["git", "-C", ROOT, *args], capture_output=True, text=True)


def done_stages():
    """Finished stages are recorded in commit messages, so they follow your git history."""
    nums = re.findall(r"^Stage-Done: ([\d ]+)$", git("log", "--format=%B").stdout, re.M)
    return {int(x) for line in nums for x in line.split()}


def current(done):
    return next((s for s in STAGES if s["n"] not in done), None)


def load_progress():
    try:
        with open(PROGRESS) as f:
            return json.loads(f.read().split("=", 1)[1].rstrip(";\n"))
    except (OSError, ValueError, IndexError):
        return {}


def save_progress(done, **last):
    cur, old = current(done), load_progress()
    data = {"done": sorted(done), "current": cur["slug"] if cur else None, "last": last or old.get("last"), "page": old.get("page")}
    with open(PROGRESS, "w") as f:
        f.write("window.PROGRESS = " + json.dumps(data) + ";\n")


def find(arg):
    """'12', 'la7', 'lists' or 'all' -> list of stages."""
    if arg == "all":
        return STAGES
    for sec in SECTIONS:
        if arg.lower() in (sec["key"], sec["title"].lower()):
            return sec["stages"]
    hit = [s for s in STAGES if s["slug"] == arg or (arg.isdigit() and s["n"] == int(arg))]
    if not hit:
        sys.exit("No stage called %r. Use a number from 1 to %d, or a section: %s" % (arg, len(STAGES), ", ".join(s["key"] for s in SECTIONS)))
    return hit


def errors_only(text):
    """Drop compiler warnings, so that the error is easy to find."""
    keep, out = True, []
    for line in text.splitlines():
        plain = re.sub(r"\x1b\[[\d;]*m", "", line)
        if re.match(r"(error|warning)\b", plain):
            keep = plain.startswith("error")
        if keep:
            out.append(line)
    return "\n".join(out).strip() or text


def build():
    """Compile once, then run the binary directly. STAGE_SERVER overrides the program to test."""
    if os.environ.get("STAGE_SERVER"):
        return shlex.split(os.environ["STAGE_SERVER"])
    print(dim("Building your server... (the first build takes longer)"), flush=True)
    try:
        r = subprocess.run(["cargo", "build", "--release", "--quiet", "--target-dir", "target", "--color", "always" if COLOR else "never"],
                           cwd=ROOT, stderr=subprocess.PIPE, text=True, errors="replace")
    except FileNotFoundError:
        sys.exit("cargo was not found. Install Rust from https://rustup.rs, then try again.")
    if r.returncode:
        print(errors_only(r.stderr))
        print(red("\nYour code does not compile yet.") + " Fix the first error above, then run ./stage test again.")
        sys.exit(1)
    with open(os.path.join(ROOT, "Cargo.toml")) as f:
        name = re.search(r'^\s*name\s*=\s*"([^"]+)"', f.read(), re.M).group(1)
    return [os.path.join(ROOT, "target", "release", name)]


def run_one(argv, check, kind="basic", title="", fix="", should=""):
    """Run one check on a fresh server. Return (None, its note) or (an explanation of the failure, None)."""
    env = Env(argv)
    try:
        try:
            return None, check(env)
        except OSError as e:
            raise Fail("The connection to your server broke. (%s)" % e)
        except (IndexError, KeyError, TypeError, ValueError, AttributeError) as e:
            raise Fail("The reply does not have the expected shape. See the last reply below. (%s)" % e)
    except Fail as e:
        out = env.server_output(40)
        why = explain(kind, title, e, fix, title or should, env.log[-14:], "\n".join(out))
        why["output"] = out[-12:]
        return json.loads(json.dumps(why).replace(env.tmp, "<test folder>")), None  # its real path is long and random
    finally:
        env.close()


def checks_of(s, skip_speed=False):
    """All checks of a stage as (kind, title, function, fix): the basic one first, then edge cases, then speed."""
    return ([("basic", "", CHECKS[s["slug"]], "")] + [("edge", t, fn, fix) for t, fn, fix in EDGES.get(s["slug"], [])]
            + [("speed", t, fn, fix) for t, fn, fix in SPEED.get(s["slug"], []) if not skip_speed])


def bullets(s, heading):
    """The list under a heading on the stage's page, without code blocks."""
    text = s["body"].partition("### %s\n" % heading)[2].partition("\n### ")[0]
    return re.findall(r"^- (.*)$", re.sub(r"^```.*?^```$", "", text, flags=re.M | re.S), re.M)


def report(s, why):
    """The explanation as text for the terminal. The page shows the same."""
    block = lambda text, pad="  ": "\n".join(pad + l for l in text.splitlines())
    out = [bold("Stage %d: %s" % (s["n"], s["title"]))]
    if why["title"]:
        out.append(("Speed check: " if why["kind"] == "speed" else "Edge case: ") + why["title"])
    out += ["", bold(red("What went wrong")), block(why["problem"])]
    if why["sent"]:
        out.append("  Last command sent: " + why["sent"])
    for name, x in (("Expected", why["want"]), ("Your server sent" if why["kind"] != "speed" else "Measured", why["got"])):
        if x:
            out += ["", bold(name), block(x["say"])]
            if x["raw"]:
                out.append(dim("  bytes: " + x["raw"]))
    out += ["", bold(green("How to fix it"))] + ["  - " + f for f in why["fix"]]
    if why["kind"] == "basic":
        out += ["  - " + h for h in bullets(s, "Hints")]
    if why["log"]:
        out += ["", bold("Step by step")] + ["  " + l for l in why["log"]]
    if why["output"]:
        out += ["", bold("Your server printed")] + ["  " + l for l in why["output"]]
    return "\n".join(out)


def take_turn():
    """Two test runs at once would talk to each other's servers, because both use port 6379."""
    lock = open(os.path.join(tempfile.gettempdir(), "stage-tests.lock"), "w")
    if fcntl:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print(dim("Another test run is in progress. Waiting for it to finish..."), flush=True)
            fcntl.flock(lock, fcntl.LOCK_EX)
    return lock  # released when it is closed or the program ends


def listing(nums):
    nums = [str(n) for n in nums]
    return ("stages " if len(nums) > 1 else "stage ") + (", ".join(nums[:-1]) + " and " if len(nums) > 1 else "") + nums[-1]


def run_tests(todo, skip_speed=False):
    """Run all stages. A broken submitted stage doesn't end the run, so you see everything that a change broke."""
    argv, turn = build(), take_turn()  # keep `turn`: closing it would let the next run start
    done, started, count = done_stages(), time.time(), 0
    failed, first = [], None
    for s in todo:
        print("%3d  %-44s" % (s["n"], s["title"]), end=" ", flush=True)
        why, notes, checks = None, [], checks_of(s, skip_speed)
        for kind, title, fn, fix in checks:
            why, note = run_one(argv, fn, kind, title, fix, "\n".join(bullets(s, "What the test checks")))
            if why:
                break
            count += 1
            if note:
                notes.append(note)
        if not why:
            print(green("passed") + dim("  %d check%s" % (len(checks), "" if len(checks) == 1 else "s")))
            for note in notes:
                print(dim("       speed: " + note))
            continue
        print(red("too slow" if kind == "speed" else "failed"))
        failed.append(s)
        first = first or (s, kind, why)
        if s["n"] not in done or len(failed) == 5:
            break
    if not failed:
        print(green("\n%d stage%s passed" % (len(todo), "" if len(todo) == 1 else "s")) + dim(", %d check%s in %.1f s" % (count, "" if count == 1 else "s", time.time() - started)))
        save_progress(done, slug=todo[-1]["slug"], ok=True, broken=[])
        return True
    s, kind, why = first
    broken = [x["n"] for x in failed if x["n"] in done]
    print("\n" + report(s, why) + "\n")
    if broken:
        print(red("You submitted %s before, but %s now." % (listing(broken), "it fails" if len(broken) == 1 else "they fail")))
        if kind == "basic" and git("diff", "--quiet", "HEAD", "--", "src").returncode == 1:
            print("A change since your last commit probably broke this. To see your changes: git diff HEAD -- src")
        print("Fix stage %d first. Nothing can be submitted until every earlier stage passes." % s["n"])
    print("The same explanation is on the page of stage %d: ./stage guide" % s["n"])
    print(dim("Test just this stage: ./stage test %d --only" % s["n"]))
    save_progress(done, slug=s["slug"], ok=False, why=why, broken=broken)
    return False


NEEDS = {"locking": "transactions", "geospatial": "sorted-sets"}  # every section also needs Basics


def with_earlier(targets, done):
    """The targets, what you have submitted, and every stage that the targets build on."""
    want = {s["n"] for s in targets} | done
    for t in targets:
        needs = {"basics", NEEDS.get(t["section"])}
        want |= {s["n"] for s in STAGES if (s["section"] == t["section"] and s["n"] <= t["n"]) or (s["section"] in needs and t["section"] not in needs)}
    return [s for s in STAGES if s["n"] in want]


def options(args, *known):
    """Split the arguments into words and flags."""
    flags = [a for a in args if a.startswith("--")]
    bad = [a for a in flags if a not in known]
    if bad:
        sys.exit("Unknown option %s. Known here: %s" % (bad[0], ", ".join(known)))
    return [a for a in args if a not in flags], flags


def cmd_test(args):
    args, flags = options(args, "--only", "--skip-speed")
    done = done_stages()
    targets = find(args[0]) if args else [current(done) or STAGES[-1]]
    todo = targets if "--only" in flags else with_earlier(targets, done)
    ok = run_tests(todo, "--skip-speed" in flags)
    new = [s for s in targets if s["n"] not in done]
    if ok and new and "--only" not in flags:
        print("Commit it with: ./stage submit" + ("" if new[-1] is current(done) else " %d" % new[-1]["n"]))
    elif ok and "--only" in flags:
        print(dim("Only this was tested. Run ./stage test %s before you submit." % args[0] if args else "Only this was tested."))
    sys.exit(0 if ok else 1)


def cmd_submit(args):
    args, flags = options(args, "--skip-speed")
    if git("rev-parse", "--git-dir").returncode:
        sys.exit("Your progress is stored in git commits, but this folder is not a git repository yet. Run this once, then submit again:\n  git init && git add -A && git commit -m \"Start\"")
    done = done_stages()
    target = find(args[0])[-1] if args else current(done)
    if not target:
        sys.exit("Nothing to submit: all stages are done.")
    if target["n"] in done:
        sys.exit("Nothing to submit: stage %d is already done." % target["n"])
    todo = with_earlier([target], done)
    pending = [s for s in todo if s["n"] not in done]
    if not run_tests(todo, "--skip-speed" in flags):
        sys.exit(1)
    paths = [p for p in ("src", "tests", "Cargo.toml", "Cargo.lock", "build.rs") if os.path.exists(os.path.join(ROOT, p))]
    msg = "Stage %02d: %s\n\nStage-Done: %s" % (target["n"], target["title"], " ".join(str(s["n"]) for s in pending))
    git("add", "--", *paths)
    if git("diff", "--cached", "--quiet", "--", *paths).returncode:
        r = git("commit", "-m", msg, "--", *paths)
    else:
        r = git("commit", "--allow-empty", "--only", "-m", msg)
    if r.returncode:
        sys.exit(red("Tests passed, but git could not commit:\n") + r.stderr + r.stdout)
    done = done_stages()
    save_progress(done)
    nxt = current(done)
    print(green("Committed ") + bold("Stage %02d: %s" % (target["n"], target["title"])) + dim(" on branch " + git("branch", "--show-current").stdout.strip()))
    print("Next: %d. %s   (./stage guide)" % (nxt["n"], nxt["title"]) if nxt else "That was the last stage. Your Redis is complete.")


def cmd_status(_):
    done = done_stages()
    save_progress(done)
    for sec in SECTIONS:
        have = sum(s["n"] in done for s in sec["stages"])
        total = len(sec["stages"])
        print("%-20s %s%s  %d/%d" % (sec["title"], green("#" * have), dim("." * (total - have)) + " " * (18 - total), have, total))
    cur = current(done)
    print("\n%d of %d stages done." % (len(done), len(STAGES)) + ("  Next: %d. %s" % (cur["n"], cur["title"]) if cur else ""))
    broken = [n for n in (load_progress().get("last") or {}).get("broken", []) if n in done]
    if broken:
        print(red("In your last test run, %s failed again." % listing(broken)) + " Run ./stage test for details.")


def cmd_guide(_):
    save_progress(done_stages())
    path = os.path.join(ROOT, "guide", "index.html")
    opener = {"darwin": "open", "win32": "explorer"}.get(sys.platform, "xdg-open")
    try:
        subprocess.run([opener, path], check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        print("Open this file in your browser:\n  " + path)


def cmd_run(args):
    argv = build()
    print(dim("Starting your server. Press Ctrl-C to stop it."), flush=True)
    os.execv(argv[0], argv + args) if os.path.isabs(argv[0]) else os.execvp(argv[0], argv + args)


def pretty(x):
    return red(human(x)) if isinstance(x, Error) else human(x)


def cmd_cli(args):
    port = 6379
    if args[:1] == ["-p"] and len(args) > 1:
        port, args = int(args[1]), args[2:]
    try:
        sock = socket.create_connection(("127.0.0.1", port), timeout=2)
    except OSError:
        sys.exit("Nothing is listening on port %d. Start your server in another terminal with: ./stage run" % port)
    sock.settimeout(None)
    conn = Conn(sock, [], "you")

    def once(words):
        conn.send(*words)
        print(pretty(conn.read(FOREVER)), flush=True)
        while words[0].upper() == "SUBSCRIBE":
            print(pretty(conn.read(FOREVER)), flush=True)
    try:
        if args:
            return once(args)
        print(dim("Connected to port %d. Type a command, or Ctrl-D to quit." % port))
        try:
            import readline  # noqa: F401  (arrow keys and history)
        except ImportError:
            pass
        while True:
            try:
                words = shlex.split(input("%d> " % port))
            except ValueError as e:
                print("Could not read that: %s" % e)
                continue
            if words and words[0].lower() in ("quit", "exit"):
                return
            if words:
                once(words)
    except Fail as e:
        sys.exit(str(e))
    except (EOFError, KeyboardInterrupt):
        print()


def main():
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else "help"), sys.argv[2:]
    fn = {"test": cmd_test, "submit": cmd_submit, "status": cmd_status, "guide": cmd_guide, "run": cmd_run, "cli": cmd_cli}.get(cmd)
    if not fn:
        print(HELP)
        sys.exit(0 if cmd in ("help", "-h", "--help") else 1)
    try:
        fn(args)
    except Busy as e:
        sys.exit("\n\n" + red(str(e)))
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(130)


if __name__ == "__main__":
    main()
