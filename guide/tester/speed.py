"""Speed checks. They look for wasted work (copying, sorting, scanning, polling), not for a fast computer.

Most compare the same command on little and on much data. Limits are generous, and each check gets three tries.
A check returns a short note with what it measured."""
import statistics, time
from wire import *
from checks import Aof, Master, ensure, rdb, sub

SPEED = {}  # slug -> [(title, function, how to fix it if the check can't tell)]
TRIES = 3


def speed(slug, title, fix="Look for work that is repeated for every command: copying, sorting or searching all the data."):
    def add(fn):
        SPEED.setdefault(slug, []).append((title, fn, fix))
        return fn
    return add


def us(seconds):
    t = seconds * 1e6
    return "%.0f µs" % t if t >= 10 else "%.1f µs" % t


def growth(name, small, big, run, hint, limit=60, n=300):
    """run(size, n) does n commands on data of that size. The time per command must not grow with the size."""
    lo = hi = float("inf")
    for _ in range(TRIES):
        lo, hi = min(lo, clock(run, small, n) / n), min(hi, clock(run, big, n) / n)
        if hi <= 4 * lo or hi - lo <= limit / 1e6:
            return "%s takes %s with %s and %s with %s" % (name, us(lo), format(small, ","), us(hi), format(big, ","))
    raise Fail("%s takes longer the more data there is." % name, *compared(small, lo, big, hi), fix=hint)


def compared(small, lo, big, hi):
    """The Expected and Got lines of a check that compares two sizes."""
    return "about the same time with %s and with %s" % (format(small, ","), format(big, ",")), "%s each with %s, %s each with %s" % (us(lo), format(small, ","), us(hi), format(big, ","))


def clock(fn, *args):
    t = time.perf_counter()
    fn(*args)
    return time.perf_counter() - t


def within(seconds, what, fn, hint):
    best = float("inf")
    for _ in range(TRIES):
        best = min(best, clock(fn))
        if best <= seconds:
            return "%s: %.2f s" % (what, best)
    raise Fail("%s took too long." % what, "less than %g s" % seconds, "%.2f s" % best, fix=hint)


def idle(e, what, hint, seconds=0.7):
    """Waiting must not use the processor."""
    share = 1
    for _ in range(TRIES):
        time.sleep(0.1)
        before = e.cpu()
        time.sleep(seconds)
        share = min(share, (e.cpu() - before) / seconds)
        if share <= 0.10:
            return "%s: %.0f%% CPU" % (what, share * 100)
    raise Fail("Your server uses the processor while it has nothing to do: %s." % what, "less than 10% CPU", "%.0f%% CPU" % (share * 100), fix=hint)


def many(c, cmd, k, n, make):
    """Add n items to k, 1,000 per command."""
    c.pipeline([(cmd, k, *[x for i in range(a, min(a + 1000, n)) for x in make(i)]) for a in range(0, n, 1000)], chunk=20, timeout=20)


SLEEP = "Let the thread block in `read()` or `Condvar::wait()`. Don't loop with a short sleep, `try_recv()` or a non-blocking socket."


# ==================== Basics ====================
@speed("zu2", "30 connected clients that do nothing use almost no CPU time.")
def _(e):
    e.start()
    for c in [e.client("client %d" % i) for i in range(30)]:
        c.check("PING", to=PONG)
    return idle(e, "30 quiet clients", SLEEP)


@speed("qq0", "200 `ECHO`s, one after the other, take less than a second.")
def _(e):
    e.start()
    c = e.client()
    return within(1, "200 round trips", lambda: [c.pipeline([("ECHO", "hey")], "hey") for _ in range(200)],
                  "Something waits before each reply goes out. Build the whole reply in one `Vec<u8>` and send it with a single `write_all`.\nCall `stream.set_nodelay(true)`.")


@speed("qq0", "An argument of 5 MB comes back in less than a second.")
def _(e):
    e.start()
    c, v = e.client(), b"x" * 5_000_000
    return within(1, "ECHO with 5 MB", lambda: ensure(c.call("ECHO", v, timeout=20) == v, "The 5 MB argument came back changed."),
                  "Read through a `BufReader`, and read the data with one `read_exact` instead of byte by byte.\nIf you print every command with `println!`, remove that as well.")


def load_strings(c, n, *extra):
    c.pipeline([("SET", "%d:%d" % (n, i), i, *extra) for i in range(n)], OK, timeout=20)


def after_loading(e, name, small, big, run, extra, hint, n=300, limit=60):
    """Time the same commands while the server holds few keys, and again when it holds many."""
    e.start()
    c, took = e.client(), []
    for size in (small, big):
        load_strings(c, size, *extra)
        took.append(min(clock(run, c, n) for _ in range(TRIES + 2)) / n)
    lo, hi = took
    if hi > 4 * lo and hi - lo > limit / 1e6:
        raise Fail("%s takes longer the more keys there are." % name, *compared(small, lo, big, hi), fix=hint)
    return "%s takes %s with %s keys and %s with %s" % (name, us(lo), format(small, ","), us(hi), format(big, ","))


@speed("la7", "`GET` and `SET` are as quick with 100,000 keys as with 1,000.")
def _(e):
    return after_loading(e, "GET/SET", 1000, 100_000, lambda c, n: c.pipeline([x for i in range(n // 2) for x in (("GET", "1000:%d" % i), ("SET", "1000:%d" % i, i))]),
                         (), "Look the key up in a `HashMap`. Don't search through a list, and don't clone the whole map.")


@speed("la7", "A client that doesn't read its replies holds up nobody else.")
def _(e):
    e.start()
    slow, c = e.client("slow client"), e.client("client")
    slow.pipeline([("SET", "big", b"x" * 1_000_000)], OK)
    slow.raw_send(command("GET", "big") * 40, "40 times GET big (1 MB each) and never reads")
    time.sleep(0.2)
    try:
        c.check("SET", "k", "v", to=OK, timeout=0.5)
        c.check("GET", "k", to="v", timeout=0.5)
    except Fail as x:
        raise Fail("One client was slow to read its replies, and another client had to wait for it.", x.want, x.got or "nothing within 0.5 s", x.sent,
                   "Hold the lock only while you work with the data: build the reply, release the lock, then write to the socket.\n`let reply = run(&mut state.lock().unwrap(), &cmd);` releases it at the end of the line.")


@speed("yz1", "`GET` is as quick with 50,000 expiring keys as with 1,000.")
def _(e):
    return after_loading(e, "GET", 1000, 50_000, lambda c, n: c.pipeline([("GET", "1000:%d" % i) for i in range(n)]),
                         ("EX", 1000), "Check the expiry of the key you were asked for only, not of all keys.")


# ==================== Lists ====================
def lists(e, big=200_000):
    e.start()
    c = e.client()
    for n in (1000, big):
        many(c, "RPUSH", "list:%d" % n, n, lambda i: ("element-%d" % i,))
    return c, big


DEQUE = "Keep the list in a `VecDeque`. In a `Vec`, every other element has to move when the first one changes."


@speed("sf6", "The first 10 elements of a list with 200,000 elements, as quickly as with 1,000.", DEQUE)
def _(e):
    c, big = lists(e)
    return growth("LRANGE 0 9", 1000, big, lambda s, n: c.pipeline([("LRANGE", "list:%d" % s, 0, 9)] * n),
                  "Copy only the elements you return: `list.iter().skip(start).take(count)`. Don't clone the whole list.")


@speed("gu5", "`LPUSH` on a list with 200,000 elements, as quickly as with 1,000.", DEQUE)
def _(e):
    c, big = lists(e)
    return growth("LPUSH", 1000, big, lambda s, n: c.pipeline([("LPUSH", "list:%d" % s, "x")] * n), DEQUE)


@speed("ef1", "`LPOP` on a list with 200,000 elements, as quickly as with 1,000.", DEQUE)
def _(e):
    c, big = lists(e)
    return growth("LPOP", 1000, big, lambda s, n: c.pipeline([("LPOP", "list:%d" % s)] * n), DEQUE)


@speed("ec3", "30 clients waiting in `BLPOP` use almost no CPU time.")
def _(e):
    e.start()
    for i in range(30):
        e.client("client %d" % i).send("BLPOP", "empty-list", 0)
    return idle(e, "30 clients in BLPOP", SLEEP)


@speed("ec3", "A waiting client gets its element within 20 milliseconds of the push.")
def _(e):
    e.start()
    c, p, took = e.client("client 1"), e.client("pusher"), []
    for _ in range(15):
        c.send("BLPOP", "jobs", 0)
        time.sleep(0.02)
        t = time.perf_counter()
        p.send("RPUSH", "jobs", "x")
        c.expect(["jobs", "x"])
        took.append(time.perf_counter() - t)
        p.expect(1)
    mid = statistics.median(took)
    if mid >= 0.02:
        raise Fail("A waiting client got its element late.", "less than 20 ms after the push", "%.0f ms after the push" % (mid * 1000),
                   fix="Wake it with `Condvar::notify_all()` instead of checking again every few milliseconds.")
    return "BLPOP wakes up after %s" % us(mid)


# ==================== Streams ====================
def streams(e, big=100_000):
    e.start()
    c = e.client()
    for n in (1000, big):
        c.pipeline([("XADD", "stream:%d" % n, "%d-1" % (i + 1), "a", i) for i in range(n)], timeout=20)
    return c, big


SEARCH = "IDs are in order, so find the start with a binary search instead of looking at every entry: a `Vec` with `partition_point`, or a `BTreeMap` with `range(start..)`."


@speed("zx1", "3 entries from the middle of a stream with 100,000 entries, as quickly as with 1,000.", SEARCH)
def _(e):
    c, big = streams(e)
    return growth("XRANGE", 1000, big, lambda s, n: c.pipeline([("XRANGE", "stream:%d" % s, "%d-1" % (s // 2), "%d-1" % (s // 2 + 2))] * n), SEARCH)


@speed("um0", "The newest 2 entries of a stream with 100,000 entries, as quickly as with 1,000.", SEARCH)
def _(e):
    c, big = streams(e)
    return growth("XREAD", 1000, big, lambda s, n: c.pipeline([("XREAD", "STREAMS", "stream:%d" % s, "%d-1" % (s - 2))] * n), SEARCH)


@speed("bs1", "30 clients waiting in `XREAD BLOCK` use almost no CPU time.")
def _(e):
    e.start()
    e.client("writer").check("XADD", "s", "0-1", "a", "1", to="0-1")
    for i in range(30):
        e.client("client %d" % i).send("XREAD", "BLOCK", 60000, "STREAMS", "s", "0-1")
    return idle(e, "30 clients in XREAD BLOCK", SLEEP)


# ==================== Replication, RDB, AOF, Pub/Sub ====================
@speed("yg4", "20,000 commands from the master are applied in less than 2 seconds.")
def _(e):
    m = Master(e)
    m.start_replica()
    m.handshake()
    m.send_rdb()
    e.wait_ready(e.procs[0])
    c, t = e.client(), time.perf_counter()
    m.conn.raw_send(b"".join(command("SET", "key:%d" % i, i) for i in range(20_000)), "20,000 SET commands")
    while c.pipeline([("GET", "key:19999")])[0] != b"19999":
        if time.perf_counter() - t > 2:
            raise Fail("The replica applies commands from its master too slowly.", "20,000 commands in less than 2 s", "not finished after 2 s",
                       fix="Read from the master through one `BufReader`, and don't do slow work for each command, such as syncing a file.")
        time.sleep(0.01)
    return "20,000 commands: %.2f s" % (time.perf_counter() - t)


@speed("dq3", "A file with 100,000 keys is loaded in less than a second.")
def _(e):
    import os
    d = e.folder("rdb")
    with open(os.path.join(d, "big.rdb"), "wb") as f:
        f.write(rdb([("key:%d" % i, i, None) for i in range(100_000)]))

    def load():
        e.start("--dir", d, "--dbfilename", "big.rdb")
        e.client().check("GET", "key:99999", to="99999", timeout=10)

    def once():
        try:
            load()
        finally:
            e.kill()
    return within(1, "Loading 100,000 keys", once, "Read the file once with `fs::read` and move through it with a position. Don't remove bytes from the front of a `Vec`.")


@speed("fi1", "With `appendfsync everysec`, 1,000 `SET`s take less than a second.")
def _(e):
    Aof(e, b"", "--appendfsync", "everysec")
    c = e.client()
    return within(1, "1,000 SETs with everysec", lambda: [c.pipeline([("SET", "k", i)], OK) for i in range(1000)],
                  "Call `sync_data()` after each write only with `always`. With `everysec`, write to the file each time and let one thread sync it once a second.\nKeep the file open between writes.")


@speed("kn2", "A log with 50,000 commands is replayed in less than 2 seconds.")
def _(e):
    a = Aof(e, b"".join(command("SET", "key:%d" % i, i) for i in range(50_000)))

    def once():
        a.restart()
        e.client().check("GET", "key:49999", to="49999", timeout=10)
    return within(2, "Replaying 50,000 commands", once, "Read the log through a `BufReader`, and don't write to the log or sync it during the replay.")


@speed("dn4", "30 subscribers waiting for messages use almost no CPU time.")
def _(e):
    e.start()
    for i in range(30):
        sub(e.client("subscriber %d" % i), "news", 1)
    return idle(e, "30 subscribers", SLEEP)


# ==================== Sorted sets and bitmaps ====================
def zsets(e, big=50_000):
    e.start()
    c = e.client()
    for n in (1000, big):
        many(c, "ZADD", "zset:%d" % n, n, lambda i: (i * 7919 % n, "member-%d" % i))
    return c, big


SORTED = "Keep the members in order all the time, so that nothing has to be sorted when a command arrives: a `HashMap` from member to score, and next to it a `BTreeSet` or a sorted `Vec` of `(score, member)`."


@speed("ct1", "`ZADD` on a set with 50,000 members, nearly as quickly as with 1,000.", SORTED)
def _(e):
    c, big = zsets(e)
    return growth("ZADD", 1000, big, lambda s, n: c.pipeline([("ZADD", "zset:%d" % s, i * 31 % s, "new-%d" % i) for i in range(n)]), SORTED, limit=400, n=100)


@speed("lg6", "`ZRANK` in a set with 50,000 members doesn't sort the set each time.", SORTED)
def _(e):
    c, big = zsets(e)
    return growth("ZRANK", 1000, big, lambda s, n: c.pipeline([("ZRANK", "zset:%d" % s, "member-%d" % (i * 7)) for i in range(n)]), SORTED, limit=1000, n=60)


@speed("ic1", "The first 10 of 50,000 members, nearly as quickly as of 1,000.", SORTED)
def _(e):
    c, big = zsets(e)
    return growth("ZRANGE 0 9", 1000, big, lambda s, n: c.pipeline([("ZRANGE", "zset:%d" % s, 0, 9)] * n), SORTED, limit=400, n=100)


@speed("yf6", "Changing one bit of a 10 MB bitmap, as quickly as of a small one.")
def _(e):
    e.start()
    c = e.client()
    for n in (8000, 80_000_000):
        c.pipeline([("SETBIT", "bits:%d" % n, n - 1, 1)], 0, timeout=10)
    return growth("SETBIT", 8000, 80_000_000, lambda s, n: c.pipeline([("SETBIT", "bits:%d" % s, i * 8, i & 1) for i in range(n)]),
                  "Change the byte where it is, with `get_mut()` on the stored `Vec<u8>`. Don't clone the value and insert it again.", n=100)
