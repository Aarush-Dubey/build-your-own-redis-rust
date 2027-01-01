"""Turn a failed check into an explanation: what went wrong, what was expected, and how to fix it."""
import re
from wire import Error, Simple, NIL, NIL_ARRAY, encode, human, show


def kind_of(x):
    if x is NIL:
        return "a null bulk string (`$-1\\r\\n`)"
    if x is NIL_ARRAY:
        return "a null array (`*-1\\r\\n`)"
    if isinstance(x, Simple):
        return "a simple string (starts with `+`)"
    if isinstance(x, Error):
        return "an error (starts with `-`)"
    if isinstance(x, int):
        return "an integer (starts with `:`)"
    if isinstance(x, list):
        return "an array (starts with `*`)"
    return "a bulk string (starts with `$`)"


def how_to_write(x):
    if isinstance(x, Simple):
        return "Write it as `+%s\\r\\n`." % x.decode(errors="replace")
    if isinstance(x, int):
        return "Write it as `:%d\\r\\n`." % x
    if x is NIL or x is NIL_ARRAY:
        return "Write it as `%s`." % show(x)[1:-1]
    if isinstance(x, list):
        return "Write `*<number of items>\\r\\n` first, and then each item as a reply of its own."
    if isinstance(x, Error):
        return "Write `-`, the message and `\\r\\n`."
    return "Write `$<length in bytes>\\r\\n`, then the bytes, then `\\r\\n`."


def differs(a, c):
    return encode(a) != encode(c)


def compare(want, got, where=""):
    """Name the difference between two replies, and what to do about it."""
    the = where or "The reply"
    if isinstance(got, Error) and not isinstance(want, Error):
        text = got.decode(errors="replace")
        if "unknown command" in text.lower():
            return the + " says that your server doesn't know this command.", "Add an arm for the command to your `match`. Compare names in uppercase, so that `get` and `GET` are the same."
        return "%s is an error, but this command should work." % the, "Find the place in your code that returns `%s`, and check why it is reached here." % text
    if type(want) is not type(got) or (want in (NIL, NIL_ARRAY)) and want is not got:
        if got is NIL or got is NIL_ARRAY:
            if want is NIL or want is NIL_ARRAY:
                return "%s is the wrong kind of null: %s instead of %s." % (the, kind_of(got), kind_of(want)), "Redis has two nulls: `$-1\\r\\n` stands for a missing string and `*-1\\r\\n` for a missing array. " + how_to_write(want)
            return "%s is null, but there should be a value." % the, "Check that the value was stored, that it is stored under exactly this key, and that it wasn't removed too early."
        if want is NIL or want is NIL_ARRAY:
            return "%s should be null, because there is no such value." % the, "Return null when the lookup finds nothing. " + how_to_write(want)
        same_text = not isinstance(want, list) and not isinstance(got, list) and text_of(want) == text_of(got)
        return ("%s has the right content but the wrong type. It is %s, and it should be %s." if same_text else "%s has the wrong type. It is %s, and it should be %s.") % (the, kind_of(got), kind_of(want)), how_to_write(want)
    if isinstance(want, list):
        for i, (w, g) in enumerate(zip(want, got)):
            if differs(w, g):
                inner = "Item %d%s" % (i + 1, " of " + where[0].lower() + where[1:] if where else " of the array")
                more = " The array also has %d items instead of %d." % (len(got), len(want)) if len(want) != len(got) else ""
                problem, fix = compare(w, g, inner)
                return problem + more, fix
        return "%s has %d item%s, and it should have %d." % (the, len(got), "" if len(got) == 1 else "s", len(want)), "Check where your range starts and ends, and whether the last item is included." if want and got else "Check which elements your code collects, and that `*<count>` is the number of items."
    if isinstance(want, Error):
        return "%s is an error, but with a different message." % the, "Clients compare this text. Copy it exactly: `%s`" % want.decode(errors="replace")
    if isinstance(want, int):
        return "%s is %d, and it should be %d." % (the, got, want), ""
    if len(want) != len(got) and not isinstance(want, Simple):
        return "%s has the right type but the wrong content: %d bytes instead of %d." % (the, len(got), len(want)), ""
    return "%s has the right type but the wrong content." % the, ""


def text_of(x):
    return b"%d" % x if isinstance(x, int) else bytes(x)


def side(x):
    """One line of the comparison: how redis-cli would show it, and the bytes."""
    if x is None:
        return None
    if isinstance(x, str):
        return {"say": x, "raw": ""}
    say = human(x)
    return {"say": say if len(say) <= 600 else say[:600] + " ...", "raw": show(encode(x))}


def crash(output):
    """A panic or an abort in the server's output: (what happened, how to fix it)."""
    found = re.findall(r"panicked at ([^\n]+?):(\d+):\d+:\n\s*([^\n]+)", output)
    if found:
        path, line, why = found[0]
        if "PoisonError" in why and len(found) == 1:
            why += " (an earlier panic happened while the lock was held)"
        fix = "Look at line %s of `%s`. " % (line, path)
        if "index out of bounds" in why:
            fix += "Check the length first, or use `.get(i)`, which returns `None` instead of panicking."
        elif "unwrap()" in why:
            fix += "Replace the `unwrap()` with a `match` or `?`, and reply with an error when the value isn't there."
        elif "overflow" in why:
            fix += "Use `checked_add` or `checked_sub`, and handle `None`."
        else:
            fix += "Return an error there instead of panicking."
        return "Your code panicked at `%s:%s`: %s" % (path, line, why), fix
    found = re.search(r"memory allocation of (\d+) bytes failed", output)
    if found:
        return ("Your program asked for %s bytes of memory and was ended." % format(int(found[1]), ","),
                "A client sent this length. Check that it is reasonable before you call `vec![0; len]` or `with_capacity(len)`.")


def command_before(log, sent):
    """The command that the same client sent before `sent`, if that one got a reply."""
    lines = [re.match(r"(.+?)  (sends|gets) +(.*)", l) for l in log]
    lines = [m.groups() for m in lines if m]
    if not sent or not lines or lines[-1][1:] != ("sends", sent):
        return ""
    mine = [l for l in lines[:-1] if l[0] == lines[-1][0]]
    return mine[-2][2] if len(mine) >= 2 and mine[-1][1] == "gets" and mine[-2][1] == "sends" else ""


def explain(kind, title, fail, own_fix, should, log, output):
    """Everything the terminal and the page show about one failure. should: what the check wants, in words."""
    text, want, got, fixes = str(fail), fail.want, fail.got, []
    if want is None or got is None:  # some messages carry these as indented lines
        for name, value in re.findall(r"^  (expected(?: about)?|got(?: so far)?) +(.*)$", text, re.M):
            if name.startswith("exp") and want is None:
                want = value
            elif name.startswith("got") and got is None:
                got = value
    problem = re.sub(r"^  (?:expected(?: about)?|got(?: so far)?) +.*\n?", "", text, flags=re.M).strip()
    if isinstance(got, str) and text.startswith("Timed out"):
        if "got so far" in text:
            problem = "The reply is incomplete. Your server sent the beginning, and the tester waited in vain for the rest."
            fixes.append("Check the numbers: `$<length>` must be the number of bytes that follow, and `*<count>` the number of items. Every line ends with `\\r\\n`.")
        else:
            problem = "Your server sent no reply."
            if kind == "basic":
                fixes.append("Make sure that every path through your code writes a reply. If no arm of your `match` fits the command, nothing is sent.")
    elif text.startswith("Your server closed the connection"):
        problem = "Your server closed the connection instead of replying." if "waited for" in text else text
        got = got or "nothing, the connection was closed"
        before = command_before(log, fail.sent)
        if before:
            problem += "\nThe command before it, `%s`, still got its reply. Look for a `return` or an error right after that reply." % before
        if kind == "basic":
            fixes.append("Your client loop ended or its thread panicked. Return only when the client has left, and answer everything else with a reply.")
    elif isinstance(want, str) and isinstance(got, Error):
        problem = "Your server replied with an error, but the message is different."
    elif isinstance(want, str) and text.startswith("Expected an error"):
        problem = "This command should give an error, but your server replied %s." % kind_of(got).split(" (")[0].replace("a ", "with a ", 1).replace("an ", "with an ", 1)
    elif want is not None and got is not None and not isinstance(want, str) and not isinstance(got, str):
        problem, fix = compare(want, got)
        if fix:
            fixes.append(fix)
    elif text.startswith("Unexpected error"):
        problem, fix = compare(Simple(b""), got)
        fixes.append(fix)
    if kind == "speed":
        own_fix = fail.fix or own_fix
        if text.startswith("Timed out"):
            problem, want, got = "Your server needed too long to answer.", want or "an answer within the time limit", "no answer in time"
    died = crash(output)
    if died:
        problem, fixes = died[0] + "\n" + problem, [died[1]]
    elif own_fix or fail.fix:
        fixes = []  # the check knows better than the general advice
    fixes += [f for f in (own_fix or fail.fix).split("\n") if f]
    return {"kind": kind, "title": title, "problem": problem, "sent": fail.sent, "want": side(should if want is None else want), "got": side(got), "fix": fixes, "log": log}
