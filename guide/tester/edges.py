"""Harder cases for the stages in checks.py. Each title is also shown on the stage's page of the guide.

A case may only use commands from its own section up to its own stage, from Basics, and from a section it builds on."""
import os, random, threading, time
from wire import *
from checks import Aof, FIVE, Master, ORDER, PLACES, Replica, TOO_SMALL, ZERO_ID, NOT_INT, decode_all, ensure, expect_keys, fill, geoadd, number, rdb, setbits, start_rdb, sub, zadd

EDGES = {}  # slug -> [(title, function, how to fix it)]
WRONG_TYPE = Error(b"WRONGTYPE Operation against a key holding the wrong kind of value")
BINARY = b"\x00\r\n\xff$5\r\n"


def edge(slug, title, fix):
    def add(fn):
        EDGES.setdefault(slug, []).append((title, fn, fix))
        return fn
    return add


def too_few(c, *cmd):
    c.send(*cmd)
    c.expect_error("ERR", "wrong number of arguments")


def together(*jobs):
    """Run functions at the same time and report the first failure."""
    errors = []

    def guard(fn):
        try:
            fn()
        except Exception as x:
            errors.append(x)
    threads = [threading.Thread(target=guard, args=(j,), daemon=True) for j in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if errors:
        raise errors[0]


# ==================== Basics ====================
@edge("wy1", "When a client leaves, the next one can connect. Five clients come and go.",
      "When `read` returns 0, leave the loop for this client, but keep accepting. The loop over `listener.incoming()` must never end because one client left.")
def _(e):
    e.start()
    for i in range(5):
        c = e.client("client %d" % (i + 1))
        c.check("PING", to=PONG)
        c.close()


@edge("zu2", "50 clients are connected at once, and each one gets its answers.",
      "Give every client its own thread with `thread::spawn`, and go straight back to accepting.")
def _(e):
    e.start()
    cs = [e.client("client %d" % (i + 1)) for i in range(50)]
    for c in cs[::-1] + cs:
        c.check("PING", to=PONG)


@edge("zu2", "A client whose connection breaks off doesn't disturb the others.",
      "An error on one connection must end only that connection. Handle it inside the client's thread, and don't `unwrap()` reads, writes or `set_nodelay`.")
def _(e):
    e.start()
    c = e.client("client 1")
    for i in range(5):
        other = e.client("client %d" % (i + 2))
        other.send("PING")
        other.reset()
        c.check("PING", to=PONG)
    e.client("new client").check("PING", to=PONG)


@edge("qq0", "`PING` still works, before and after an `ECHO`.",
      "Match on the command name, with one arm for `PING` and one for `ECHO`. Adding a command must not replace the one before.")
def _(e):
    e.start()
    c = e.client()
    c.check("PING", to=PONG)
    c.check("ECHO", "hey", to="hey")
    c.check("ping", to=PONG)


@edge("qq0", "A command that arrives in small pieces.",
      "One `read` may return only part of a command. Use a `BufReader` with `read_until` or `read_line` for the lines and `read_exact` for the data. They wait for the rest.")
def _(e):
    e.start()
    c, w = e.client(), word()
    c.send_slowly(command("ECHO", w), 3)
    c.expect(w)


@edge("qq0", "Several commands that arrive in one packet. Each gets its reply, in order.",
      "Create the `BufReader` once per connection, before the loop. A new one for each command throws away the bytes that the old one had read already.")
def _(e):
    e.start()
    c, ws = e.client(), words(5)
    c.raw_send(b"".join(command("ECHO", w) for w in ws) + command("PING"))
    for w in ws:
        c.expect(w)
    c.expect(PONG)


@edge("qq0", "Arguments that are empty, contain `\\r\\n`, or are not valid UTF-8.",
      "Keep arguments as `Vec<u8>`. Don't turn them into a `String`, don't trim them, and read exactly as many bytes as `$<length>` says.")
def _(e):
    e.start()
    c = e.client()
    for v in (b"", b"\r\n", BINARY, bytes(range(256))):
        c.check("ECHO", v, to=v)


@edge("qq0", "`ECHO` without an argument and an unknown command each get an error, and the connection stays usable.",
      "Use `cmd.get(1)` and reply `-ERR wrong number of arguments for 'echo' command\\r\\n` when it is `None`. Give the `match` a last arm that replies `-ERR unknown command '...'\\r\\n`. Don't `return` in either case.")
def _(e):
    e.start()
    c = e.client()
    too_few(c, "ECHO")
    c.send("NOSUCHCOMMAND", "x")
    c.expect_error("ERR", "unknown command")
    c.check("ECHO", "hey", to="hey")


@edge("qq0", "A client that leaves halfway through a command, or claims an impossible length (`$9000000000000000000`), doesn't stop the server.",
      "Check the number before you use it: return an error if a bulk string is longer than 512 MB (`512 * 1024 * 1024`) or an array has more than about a million items. Do this before `vec![0; len]`, which ends the whole program if the memory isn't there.")
def _(e):
    e.start()
    c = e.client("client 1")
    for data in (b"*2\r\n$4\r\nEC", b"*1\r\n$9000000000000000000\r\n", b"*9000000000000000000\r\n", b"*1\r\n$-5\r\n", b"*x\r\n"):
        bad = e.client("bad client")
        bad.raw_send(data)
        time.sleep(0.03)
        bad.close()
        ensure(e.procs[0].poll() is None, "Your server stopped after a client sent %s. Only that client should be cut off." % show(data))
        c.check("ECHO", "hey", to="hey")


@edge("la7", "Keys are case-sensitive, and values may be empty or hold any bytes.",
      "Only command names ignore case. Use the key exactly as it was sent, as `Vec<u8>`, and allow a length of 0.")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("SET", k, "lower", to=OK)
    c.check("SET", k.upper(), "upper", to=OK)
    c.check("GET", k, to="lower")
    c.check("GET", k.upper(), to="upper")
    for v in (b"", BINARY):
        c.check("SET", BINARY, v, to=OK)
        c.check("GET", BINARY, to=v)


@edge("la7", "`GET` and `SET` with too few arguments get an error, and every client can carry on.",
      "Check `cmd.len()` before you use `cmd[1]` or `cmd[2]`, and reply `-ERR wrong number of arguments for 'get' command\\r\\n`. A panic while the lock is held poisons the `Mutex` and breaks every other client.")
def _(e):
    e.start()
    c, other = e.client("client 1"), e.client("client 2")
    other.check("SET", "k", "v", to=OK)
    too_few(c, "GET")
    too_few(c, "SET", "k")
    c.check("GET", "k", to="v")
    other.check("SET", "k", "v2", to=OK)


@edge("la7", "20 clients write at the same time, and no value is lost.",
      "Keep the data in one `Arc<Mutex<State>>`, and change the map in place while you hold the lock. Don't copy the map, change the copy and put it back.")
def _(e):
    e.start()
    cs = [e.client("client %d" % i) for i in range(20)]
    together(*[lambda c=c, i=i: c.pipeline([("SET", "key-%d-%d" % (i, j), "v%d-%d" % (i, j)) for j in range(100)], OK) for i, c in enumerate(cs)])
    got = cs[0].pipeline([("GET", "key-%d-%d" % (i, j)) for i in range(20) for j in range(100)])
    lost = sum(g != b"v%d-%d" % (n // 100, n % 100) for n, g in enumerate(got))
    ensure(not lost, "%d of 2000 values are missing or wrong after 20 clients wrote at the same time." % lost)


@edge("yz1", "A plain `SET` removes the old expiry.",
      "Replace the whole entry on `SET`: the value and its expiry together. Without `EX` or `PX`, the new expiry is `None`.")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("SET", k, "old", "px", 100, to=OK)
    c.check("SET", k, "new", to=OK)
    e.wait(0.2)
    c.check("GET", k, to="new")


@edge("yz1", "With `EX 1`, the key is still there after 0.7 seconds and gone after 1.2.",
      "`EX` is in seconds and `PX` in milliseconds. Turn both into a point in time: now plus the duration.")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("SET", k, "v", "EX", 1, to=OK)
    e.wait(0.7)
    c.check("GET", k, to="v")
    e.wait(0.5)
    c.check("GET", k, to=NIL)


@edge("yz1", "`SET key value PX abc` gets the error `ERR value is not an integer or out of range` and changes nothing.",
      "Parse the number first, and return the error if that fails. Only then store the new value.")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("SET", k, "old", to=OK)
    c.check("SET", k, "new", "PX", "abc", to=NOT_INT)
    c.check("GET", k, to="old")


# ==================== Lists ====================
@edge("mh6", "`RPUSH` on a string and `GET` on a list get the `WRONGTYPE` error, and change nothing.",
      "Look at the type of the stored value first. If it is the wrong one, reply `-WRONGTYPE Operation against a key holding the wrong kind of value\\r\\n` (without `ERR`) and change nothing.")
def _(e):
    e.start()
    c, (k1, k2) = e.client(), words(2)
    c.check("SET", k1, "text", to=OK)
    c.check("RPUSH", k1, "x", to=WRONG_TYPE)
    c.check("GET", k1, to="text")
    c.check("RPUSH", k2, "x", to=1)
    c.check("GET", k2, to=WRONG_TYPE)
    too_few(c, "RPUSH", k2)


@edge("lx4", "1,000 elements in one command. A second list stays separate.",
      "Loop over all of `cmd[2..]`, and store each list under its own key.")
def _(e):
    e.start()
    c, (k1, k2) = e.client(), words(2)
    c.check("RPUSH", k1, "x", to=1)
    c.send("RPUSH", k2, *range(1000))
    c.expect(1000)
    c.check("RPUSH", k1, "y", to=2)


@edge("sf6", "Repeated and empty elements keep their places.",
      "A list keeps every element, even equal or empty ones. Use a `VecDeque`, not a set, and don't filter out empty strings.")
def _(e):
    e.start()
    c, k, v = e.client(), word(), ["a", "", "a", "b", ""]
    c.check("RPUSH", k, *v, to=5)
    c.check("LRANGE", k, 0, 9, to=v)


@edge("gu5", "`LPUSH` and `RPUSH` used in turn on one list.",
      "`RPUSH` is `push_back` and `LPUSH` is `push_front`, both on the same `VecDeque`.")
def _(e):
    e.start()
    c, k = e.client(), word()
    for i, (cmd, v) in enumerate((("RPUSH", "c"), ("LPUSH", "b"), ("RPUSH", "d"), ("LPUSH", "a"))):
        c.check(cmd, k, v, to=i + 1)
    c.check("LRANGE", k, 0, -1, to=["a", "b", "c", "d"])


@edge("ef1", "When the last element is removed, the key is gone: `GET` returns null, not `WRONGTYPE`.",
      "After removing elements, check `list.is_empty()`, and remove the key from the map if it is.")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("RPUSH", k, "only", to=1)
    c.check("LPOP", k, to="only")
    c.check("LLEN", k, to=0)
    c.check("GET", k, to=NIL)
    c.check("RPUSH", k, "again", to=1)


@edge("jp1", "A count of 1 still replies with an array, and a count of 0 with an empty one.",
      "Decide by whether a count was given (`cmd.len() > 2`), not by how many elements came out. With a count the reply is always an array.")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("RPUSH", k, "a", "b", to=2)
    c.check("LPOP", k, 0, to=[])
    c.check("LPOP", k, 1, to=["a"])
    c.check("LLEN", k, to=1)


@edge("ec3", "If the list already has elements, `BLPOP` replies at once.",
      "Look at the list before you start to wait. Wait only if there is nothing in it.")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("RPUSH", k, "a", "b", to=2)
    c.check("BLPOP", k, 0, to=[k, "a"], timeout=0.3)
    c.check("LRANGE", k, 0, -1, to=["b"])


@edge("ec3", "One push of two elements serves two waiting clients, in the order they came. `LPUSH` wakes them too.",
      "After every push, by `RPUSH` or `LPUSH`, call `notify_all()`. The client at the front of the queue takes one element, leaves the queue, and notifies again so that the next one checks too.")
def _(e):
    e.start()
    one, two, p, k = e.client("client 1"), e.client("client 2"), e.client("pusher"), word()
    for c in (one, two):
        c.send("BLPOP", k, 0)
        time.sleep(0.1)
    p.check("RPUSH", k, "a", "b", to=2)
    one.expect([k, "a"])
    two.expect([k, "b"])
    one.send("BLPOP", k, 0)
    time.sleep(0.1)
    p.check("LPUSH", k, "c", to=1)
    one.expect([k, "c"])
    p.check("LLEN", k, to=0)


@edge("xj7", "A client that timed out takes nothing from the next push.",
      "Remove the client from the waiting queue in every case: when it got an element and when the time ran out.")
def _(e):
    e.start()
    c, other, k = e.client("client 1"), e.client("client 2"), word()
    c.check("BLPOP", k, 0.1, to=NIL_ARRAY)
    other.check("RPUSH", k, "a", to=1)
    other.check("LRANGE", k, 0, -1, to=["a"])
    c.check("BLPOP", k, 0.1, to=[k, "a"])


@edge("xj7", "Pushes to other lists don't make the timeout longer.",
      "Work out the deadline once, before the loop: `Instant::now() + timeout`. In the loop, wait only for the time that is left.")
def _(e):
    e.start()
    c, other, k = e.client("client 1"), e.client("client 2"), word()
    c.send("BLPOP", k, 0.4)
    for i in range(6):
        time.sleep(0.1)
        other.check("RPUSH", "other-list", "x", to=i + 1)
    c.expect(NIL_ARRAY, timeout=0.1)


# ==================== Streams ====================
@edge("cf6", "`XADD` on a string gets the `WRONGTYPE` error.",
      "Check the type of the stored value first, and reply with the same `WRONGTYPE` error as for lists.")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("SET", k, "text", to=OK)
    c.check("XADD", k, "0-1", "a", "1", to=WRONG_TYPE)
    c.check("GET", k, to="text")


@edge("hq8", "IDs are compared as numbers: `1-10` comes after `1-9`, and `10-0` after `9-0`.",
      "Parse both halves to `u64` and compare the pairs `(ms, seq)`. Compared as text, `10` is smaller than `9`.")
def _(e):
    e.start()
    c, k = e.client(), word()
    for i in ("1-9", "1-10", "9-0", "10-0", "1526919030474-55"):
        c.check("XADD", k, i, "a", "1", to=i)
    c.check("XADD", k, "9-99", "a", "1", to=TOO_SMALL)


@edge("hq8", "A refused `XADD` on a missing key doesn't create the stream.",
      "Check the ID before you create the stream. `entry(key).or_insert_with(...)` creates it even if you return an error afterwards.")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("XADD", k, "0-0", "a", "1", to=ZERO_ID)
    c.check("TYPE", k, to=Simple(b"none"))


@edge("xu6", "500 entries added as fast as possible all get different, growing IDs.",
      "In the same millisecond, use the last sequence number plus one. Do this under the same lock that adds the entry.")
def _(e):
    e.start()
    got = e.client().pipeline([("XADD", "s", "*", "a", i) for i in range(500)])
    ids = [tuple(map(int, bytes(g).split(b"-"))) for g in got]
    bad = next((i for i in range(1, 500) if ids[i] <= ids[i - 1]), None)
    ensure(bad is None, "Each ID must be larger than the one before, but %s came after %s." % (ids[bad or 0], ids[(bad or 1) - 1]))


@edge("xu6", "If the last entry's time is in the future, `*` keeps that time and raises the sequence number.",
      "Compare the clock with the last entry's time. If the clock isn't ahead, use the last entry's time with its sequence number plus one.")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("XADD", k, "9999999999999-5", "a", "1", to="9999999999999-5")
    c.check("XADD", k, "*", "a", "1", to="9999999999999-6")


@edge("zx1", "IDs without a sequence part: `XRANGE key 2 3` returns all of `2-*` and `3-*`.",
      "Without a `-`, use sequence 0 for the start and `u64::MAX` for the end.")
def _(e):
    e.start()
    c, k, x = e.client(), word(), []
    for i in ("1-5", "2-0", "2-9", "2-10", "3-7", "4-0"):
        c.check("XADD", k, i, "a", i, to=i)
        x.append([i, ["a", i]])
    c.check("XRANGE", k, 2, 3, to=x[1:5])
    c.check("XRANGE", k, "2-9", "2-10", to=x[2:4])


@edge("zx1", "Several fields in one entry keep their order, even if one appears twice.",
      "Keep the fields in a `Vec`, in the order they came. A `HashMap` loses the order and the duplicates.")
def _(e):
    e.start()
    c, k, f = e.client(), word(), ["z", "1", "a", "2", "z", "3"]
    c.check("XADD", k, "1-1", *f, to="1-1")
    c.check("XRANGE", k, "1-1", "1-1", to=[["1-1", f]])


@edge("zx1", "A missing key, or a range with nothing in it, gives an empty array.",
      "Return an empty array (`*0\\r\\n`) when nothing matches or the key doesn't exist. If you slice, check that the start isn't after the end.")
def _(e):
    e.start()
    c, k = e.client(), word()
    fill(c, k, 2)
    c.check("XRANGE", k, "5-0", "9-0", to=[])
    c.check("XRANGE", k, "0-2", "0-1", to=[])
    c.check("XRANGE", "missing-key", "0-1", "9-0", to=[])


@edge("ru9", "Streams with nothing new are left out. If none has anything, the reply is a null array.",
      "Collect only the streams that have entries. If none is left, reply with a null array (`*-1\\r\\n`), not with an empty one.")
def _(e):
    e.start()
    c, (k1, k2) = e.client(), words(2)
    fill(c, k1, 1)
    y = fill(c, k2, 2)
    c.check("XREAD", "STREAMS", k1, k2, "0-1", "0-1", to=[[k2, y[1:]]])
    c.check("XREAD", "STREAMS", k1, k2, "0-1", "0-2", to=NIL_ARRAY)
    c.check("XREAD", "STREAMS", "missing-key", "0-0", to=NIL_ARRAY)


@edge("bs1", "If there is something to read already, `XREAD BLOCK` replies at once.",
      "Look for entries first, and wait only if there are none.")
def _(e):
    e.start()
    c, k = e.client(), word()
    x = fill(c, k, 2)
    c.check("XREAD", "BLOCK", 2000, "STREAMS", k, "0-1", to=[[k, x[1:]]], timeout=0.5)


@edge("bs1", "Two waiting readers both get the entry, and an entry in another stream wakes neither.",
      "Use `notify_all()`, not `notify_one()`: reading removes nothing, so every reader gets the entry. After waking, each reader checks its own streams again and goes back to sleep if they have nothing new.")
def _(e):
    e.start()
    one, two, w, (k, other) = e.client("reader 1"), e.client("reader 2"), e.client("writer"), words(2)
    fill(w, k, 1)
    for c in (one, two):
        c.send("XREAD", "BLOCK", 3000, "STREAMS", k, "0-1")
    time.sleep(0.1)
    fill(w, other, 1)
    for c in (one, two):
        c.expect_silence(0.1, "An entry in a different stream must not wake this reader.")
    w.check("XADD", k, "0-2", "a", "1", to="0-2")
    for c in (one, two):
        c.expect([[k, [["0-2", ["a", "1"]]]]])


@edge("xu1", "`$` on a stream that doesn't exist yet waits for its first entry.",
      "Treat `$` on a missing stream as `(0, 0)`, and remember that ID before you start to wait.")
def _(e):
    e.start()
    c, other, k = e.client("client 1"), e.client("client 2"), word()
    c.send("XREAD", "BLOCK", 0, "STREAMS", k, "$")
    c.expect_silence(0.1, "There is nothing to read yet.")
    other.check("XADD", k, "0-1", "a", "1", to="0-1")
    c.expect([[k, [["0-1", ["a", "1"]]]]])


# ==================== Transactions ====================
@edge("si4", "10 clients run `INCR` on one key at the same time. Not one is lost.",
      "Read, add and store under one lock. If you release it in between, two clients can read the same old number.")
def _(e):
    e.start()
    cs, k = [e.client("client %d" % i) for i in range(10)], word()
    cs[0].check("SET", k, 0, to=OK)
    together(*[lambda c=c: c.pipeline([("INCR", k)] * 200) for c in cs])
    cs[0].check("GET", k, to="2000")


@edge("si4", "Negative numbers count up through zero, and `INCR` keeps the key's expiry.",
      "Parse to a signed `i64`. Change only the value and leave the expiry as it was.")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("SET", k, -1, "PX", 200, to=OK)
    c.check("INCR", k, to=0)
    c.check("INCR", k, to=1)
    e.wait(0.3)
    c.check("GET", k, to=NIL)


@edge("mk1", "`3.5`, an empty string, and a number too big for 64 bits are refused as well.",
      "Use `parse::<i64>()` on the whole text. It refuses all of these. Return the error instead of counting from 0.")
def _(e):
    e.start()
    c, k = e.client(), word()
    for v in ("3.5", "", "5 apples", "9223372036854775808"):
        c.check("SET", k, v, to=OK)
        c.check("INCR", k, to=NOT_INT)
        c.check("GET", k, to=v)


@edge("mk1", "`INCR` on the largest `i64` gets `ERR increment or decrement would overflow`.",
      "Use `checked_add(1)`, and return this error when it gives `None`.")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("SET", k, 2 ** 63 - 2, to=OK)
    c.check("INCR", k, to=2 ** 63 - 1)
    c.check("INCR", k, to=Error(b"ERR increment or decrement would overflow"))
    c.check("GET", k, to=str(2 ** 63 - 1))


@edge("we1", "A second `MULTI` gets `ERR MULTI calls can not be nested`, and the transaction stays open.",
      "When a transaction is open already, return the error and leave the queue as it is.")
def _(e):
    e.start()
    c = e.client()
    c.check("MULTI", to=OK)
    c.check("MULTI", to=Error(b"ERR MULTI calls can not be nested"))
    c.check("EXEC", to=[])


@edge("rs9", "Reads are queued too, and a client that leaves during a transaction changes nothing.",
      "Queue every command except `EXEC`, `DISCARD`, `MULTI` and `WATCH`. Keep the queue in the connection's own `Client` struct, so that it disappears with the connection.")
def _(e):
    e.start()
    c, other, k = e.client("client 1"), e.client("client 2"), word()
    other.check("SET", k, "old", to=OK)
    c.check("MULTI", to=OK)
    c.check("GET", k, to=QUEUED)
    c.check("SET", k, "new", to=QUEUED)
    c.close()
    time.sleep(0.05)
    other.check("GET", k, to="old")


@edge("fy6", "Three clients change the same key all the time, but nothing gets in between the commands of a transaction.",
      "Lock the state once, before the first queued command, and hold it until the last one is done. Your command function takes `&mut State` and must not lock by itself.")
def _(e):
    e.start()
    c, others, k, stop = e.client("client 1"), [e.client("noisy %d" % i) for i in range(3)], word(), []

    def noise(o):
        while not stop:
            o.pipeline([("INCR", k)] * 50)

    def work():
        try:
            for _ in range(60):
                got = c.pipeline([("MULTI",), ("SET", k, 0)] + [("INCR", k)] * 20 + [("EXEC",)])[-1]
                ensure(same(got, [OK] + list(range(1, 21))), "Another client's INCR ran in the middle of a transaction.\n  got  " + show(encode(got)))
        finally:
            stop.append(1)
    together(work, *[lambda o=o: noise(o) for o in others])


@edge("fy6", "A second transaction on the same connection starts empty. Missing keys give null inside the array.",
      "Take the queue out with `self.queue.take()`, so that it is empty afterwards. A null reply goes into the array as `$-1\\r\\n`.")
def _(e):
    e.start()
    c, k = e.client(), word()
    for want in (1, 2):
        c.check("MULTI", to=OK)
        c.check("INCR", k, to=QUEUED)
        c.check("GET", "missing-key", to=QUEUED)
        c.check("EXEC", to=[want, NIL])


# ==================== Optimistic locking ====================
@edge("mh8", "`INCR` counts as a change and `GET` doesn't. The client's own write before `MULTI` counts too.",
      "Raise the key's version in the one place that all writes go through, no matter which command or client it was. Don't raise it for reads.")
def _(e):
    e.start()
    a, z, k = e.client("client 1"), e.client("client 2"), word()
    for who, cmd, reply, want in ((z, ("GET", k), "1", [PONG]), (z, ("INCR", k), 2, NIL_ARRAY), (a, ("SET", k, 5), OK, NIL_ARRAY)):
        if want != NIL_ARRAY:
            a.check("SET", k, 1, to=OK)
        a.check("WATCH", k, to=OK)
        who.check(*cmd, to=reply)
        a.check("MULTI", to=OK)
        a.check("PING", to=QUEUED)
        a.check("EXEC", to=want)
        a = e.client("client 1")


@edge("mh8", "6 clients each add 1 to a key 20 times with `WATCH`, `GET` and `SET`, trying again when cancelled. The total is exactly 120.",
      "Compare the versions and run the queue under the same lock. If you release it in between, two clients can both succeed with the same number. `GET` and `WATCH` must see the current version, too.")
def _(e):
    e.start()
    cs, k = [e.client("client %d" % i) for i in range(6)], word()
    cs[0].check("SET", k, 0, to=OK)
    deadline = time.time() + 10

    def work(c):
        done = 0
        while done < 20:
            ensure(time.time() < deadline, "The clients kept cancelling each other for 10 seconds. At least one EXEC should succeed each round.")
            n = int(c.pipeline([("WATCH", k), ("GET", k)])[1])
            done += c.pipeline([("MULTI",), ("SET", k, n + 1), ("EXEC",)])[2] is not NIL_ARRAY
    together(*[lambda c=c: work(c) for c in cs])
    cs[0].check("GET", k, to="120")


@edge("fn4", "The watch list is also cleared after an `EXEC` that ran.",
      "Clear the watch list at the start of `EXEC` with `std::mem::take`, whether the transaction runs or not.")
def _(e):
    e.start()
    a, z, k = e.client("client 1"), e.client("client 2"), word()
    a.check("WATCH", k, to=OK)
    for v in (1, 2):
        a.check("MULTI", to=OK)
        a.check("SET", k, v, to=QUEUED)
        a.check("EXEC", to=[OK])
        z.check("SET", k, "changed", to=OK)


# ==================== Replication ====================
@edge("bw1", "Two servers run side by side on different ports, each with its own data.",
      "Use the port from `--port` in `TcpListener::bind`, and keep the data in memory. Two servers must not share a file.")
def _(e):
    e.start(port=free_port())
    one = e.client("client of server 1")
    e.start(port=free_port())
    two = e.client("client of server 2")
    one.check("SET", "k", "v", to=OK)
    two.check("GET", "k", to=NIL)


@edge("zn8", "A refused `SET` isn't passed on. Values with `\\r\\n` or invalid UTF-8 arrive unchanged.",
      "Pass on a write only after it succeeded, as bytes and not as a `String`.")
def _(e):
    e.start(port=free_port())
    r, c = Replica(e), e.client()
    too_few(c, "SET", "k")
    c.check("SET", "k", BINARY, to=OK)
    got = r.next_write()
    ensure(same(got, [b"SET", b"k", BINARY]), "The replica received the wrong command.\n  expected  %s\n  got       %s" % (show(command("SET", "k", BINARY)), show(encode(got))))


@edge("zn8", "5 clients write to one key at the same time. The replica gets the writes in the order the master applied them.",
      "Apply the write and send it to the replicas under the same lock. If you release it in between, two writes can overtake each other on the way.")
def _(e):
    e.start(port=free_port())
    r, cs, k = Replica(e), [e.client("client %d" % i) for i in range(5)], word()
    for turn in range(40):
        together(*[lambda c=c, i=i: c.pipeline([("SET", k, "%d-%d-%d" % (turn, i, j)) for j in range(5)], OK) for i, c in enumerate(cs)])
        for _ in range(25):
            last = r.next_write()
        got = cs[0].call("GET", k)
        ensure(last[-1] == got, "The master and its replica end with different values, so the writes were sent in a different order than they were applied.\n  master   %s\n  replica  %s" % (show(got), show(last[-1])))


@edge("hd5", "When one replica disconnects, clients notice nothing and the other replica still gets every write.",
      "When writing to a replica fails, remove it from the list and carry on with the others. Use `retain_mut`, and don't return the error to the client with `?`.")
def _(e):
    e.start(port=free_port())
    gone, r, c = Replica(e, "replica 1"), Replica(e, "replica 2"), e.client()
    c.check("SET", "k", 0, to=OK)
    gone.c.reset()
    for i in range(1, 6):
        c.check("SET", "k", i, to=OK)
    for i in range(6):
        r.expect_write("SET", "k", i)


@edge("yg4", "The RDB file and the commands arrive in small pieces, and then 1,000 commands at once.",
      "Use one `BufReader` for the whole connection to the master. Read the RDB file with `read_exact` for its stated length, and then go on reading commands from the same reader.")
def _(e):
    m = Master(e)
    m.start_replica()
    m.handshake()
    data = rdb([])
    m.conn.send_slowly(b"$%d\r\n" % len(data) + data + command("SET", "first", BINARY), 7)
    m.conn.raw_send(b"".join(command("SET", "n-%d" % (i % 50), i) for i in range(1000)), "1000 SET commands")
    e.wait_ready(e.procs[0])
    c, deadline = e.client(), time.time() + 2
    while c.call("GET", "n-49") != b"999":
        ensure(time.time() < deadline, "The replica did not apply all 1000 commands within 2 seconds.")
        time.sleep(0.05)
    c.check("GET", "first", to=BINARY)
    c.check("GET", "n-0", to="950")


@edge("na2", "While one client waits in `WAIT`, the others can still read and write.",
      "Wait on the `Condvar`, which releases the lock while it sleeps. Don't hold the lock during `thread::sleep` or while you read from a replica.")
def _(e):
    e.start(port=free_port())
    Replica(e).serve()
    c, other = e.client("client 1"), e.client("client 2")
    c.check("SET", "k", 1, to=OK)
    c.send("WAIT", 1, 700)
    time.sleep(0.05)
    other.check("SET", "k", 2, to=OK, timeout=0.4)
    other.check("GET", "k", to="2", timeout=0.4)
    c.expect(0)


# ==================== RDB persistence ====================
@edge("jz6", "If the file doesn't exist, or holds no keys, `KEYS *` returns an empty array.",
      "If the file can't be opened, start with an empty database. In the loop, handle `FF` right after the metadata.")
def _(e):
    e.start("--dir", e.folder("empty"), "--dbfilename", "missing.rdb", port=free_port())
    e.client().check("KEYS", "*", to=[])
    d = e.folder("rdb")
    with open(os.path.join(d, "dump.rdb"), "wb") as f:
        f.write(rdb([]))
    e.start("--dir", d, "--dbfilename", "dump.rdb", port=free_port())
    e.client().check("KEYS", "*", to=[])


@edge("dq3", "Values stored as numbers (`C0`, `C1` and `C2`), including negative ones.",
      "The top two bits `11` mean a number: `C0` is an `i8`, `C1` an `i16` and `C2` an `i32`, all little-endian and **signed**. Store it as text.")
def _(e):
    nums = [7, -5, 300, -300, 70000, -70000]
    c = start_rdb(e, [("n%d" % i, n, None) for i, n in enumerate(nums)])
    for i, n in enumerate(nums):
        c.check("GET", "n%d" % i, to=str(n))


@edge("dq3", "300 keys, and a value of 20,000 bytes that needs a 4-byte length.",
      "Use the same length function everywhere, for the numbers after `FB` as well. For the form `10`, skip the rest of the first byte and read the next 4 bytes as big-endian.")
def _(e):
    c = start_rdb(e, [("k%d" % i, "v%d" % i, None) for i in range(300)] + [("big", "x" * 20000, None), ("last", "z", None)])
    got = c.pipeline([("GET", "k%d" % i) for i in range(300)])
    ensure(got == [b"v%d" % i for i in range(300)], "Some of the 300 keys are missing or wrong.")
    c.check("GET", "big", to="x" * 20000)
    c.check("GET", "last", to="z")


@edge("sm4", "An expiry belongs to one key only, not to the key after it. `KEYS *` leaves out expired keys.",
      "Use `expiry.take()` when you store an entry, so that it is reset for the next one. Use your lookup with the expiry check in `KEYS` as well.")
def _(e):
    c = start_rdb(e, [("old", "1", ("ms", 1640995200000)), ("plain", "2", None), ("old2", "3", ("s", 1640995200)), ("plain2", "4", None)])
    c.check("GET", "plain", to="2")
    c.check("GET", "plain2", to="4")
    expect_keys(c, ["plain", "plain2"])


# ==================== AOF persistence ====================
@edge("pb9", "A second start with the same settings works, and leaves the files as they are.",
      "Create the directory, the log and the manifest only if they don't exist yet. If the manifest exists, read it and leave it alone.")
def _(e):
    a = Aof(e)
    before = a.read(a.name + ".manifest")
    a.restart()
    ensure(a.read(a.name + ".manifest") == before, "The manifest changed when the server was started again.\n  before  %s\n  after   %s" % (show(before), show(a.read(a.name + ".manifest"))))


@edge("dc8", "Values with `\\r\\n` or invalid UTF-8 are written byte for byte.",
      "Write with `write_all` from a `Vec<u8>`, using the same encoder as for the network. Don't use `format!` or `String` for values.")
def _(e):
    a = Aof(e, b"", "--appendfsync", "always")
    e.client().check("SET", "k", BINARY, to=OK)
    raw, want = a.read(a.file), command("SET", "k", BINARY)
    ensure(want in raw, "The log has the wrong content.\n  expected  %s\n  got       %s" % (show(want), show(raw)))


@edge("fi1", "5 clients write at the same time. The log holds 250 whole commands, and none is mixed up with another.",
      "Build the whole command as one `Vec<u8>` and write it with a single `write_all` while you hold the lock.")
def _(e):
    a, cs = Aof(e, b"", "--appendfsync", "always"), [e.client("client %d" % i) for i in range(5)]
    jobs = [[("SET", "k%d-%d" % (i, j), j) for j in range(50)] for i in range(5)]
    together(*[lambda c=c, j=j: c.pipeline(j, OK, timeout=15) for c, j in zip(cs, jobs)])
    got = [x for x in decode_all(a.read(a.file)) if isinstance(x, list) and x[0].upper() != b"SELECT"]
    ensure(sorted(got) == sorted(val([str(x) for x in cmd]) for j in jobs for cmd in j), "The log should hold each of the 250 commands exactly once, but it has %d." % len(got))


@edge("ep6", "A `SET` that was refused isn't logged.",
      "Run the command first, and log it only if the reply isn't an error.")
def _(e):
    a, c = Aof(e, None, "--appendfsync", "always"), e.client()
    too_few(c, "SET", "k")
    c.check("SET", "k", "v", to=OK)
    a.expect_log(("SET", "k", "v"))


@edge("xz2", "The server is killed and started again, twice. Everything written before is back each time.",
      "Open the log with `append(true)`, never with `File::create` or `truncate`. At the start, replay it first, and don't log the replayed commands again.")
def _(e):
    a = Aof(e, None, "--appendfsync", "always")
    for i in range(3):
        c = e.client()
        for j in range(i):
            c.check("GET", "k%d" % j, to="v%d" % j)
        if i < 2:
            c.check("SET", "k%d" % i, "v%d" % i, to=OK)
            a.restart()
    a.expect_log(("SET", "k0", "v0"), ("SET", "k1", "v1"))


# ==================== Pub/Sub ====================
@edge("hf2", "A client that subscribed twice counts once, and one that disconnected no longer counts.",
      "Keep the subscribers of a channel in a map from client ID to socket, so that one client counts once. When a client's read loop ends, remove it from all channels.")
def _(e):
    e.start()
    c, p, ch = e.client("subscriber"), e.client("publisher"), word()
    sub(c, ch, 1)
    sub(c, ch, 1)
    p.check("PUBLISH", ch, "msg", to=1)
    c.close()
    deadline = time.time() + 1
    while p.call("PUBLISH", ch, "msg") != 0:
        ensure(time.time() < deadline, "One second after the subscriber disconnected, PUBLISH still counts it.")
        time.sleep(0.05)


@edge("dn4", "Two publishers send 300 messages each. Three subscribers get all 600 whole, and in order for each publisher.",
      "Build each message as one `Vec<u8>` and send it with a single `write_all` while you hold the lock on the subscribers. Otherwise the bytes of two messages can mix.")
def _(e):
    e.start()
    subs, ps, ch = [e.client("subscriber %d" % i) for i in range(3)], [e.client("publisher %d" % i) for i in range(2)], word()
    for c in subs:
        sub(c, ch, 1)

    def listen(c):
        got = c.read_many(600, 5)
        for i in range(2):
            mine = [g[2] for g in got if isinstance(g, list) and len(g) == 3 and isinstance(g[2], bytes) and g[2].startswith(b"%d-" % i)]
            ensure(mine == [b"%d-%d" % (i, j) for j in range(300)], "Messages of publisher %d were lost, damaged or out of order." % i)
    together(*[lambda c=c: listen(c) for c in subs], *[lambda p=p, i=i: p.pipeline([("PUBLISH", ch, "%d-%d" % (i, j)) for j in range(300)], 3) for i, p in enumerate(ps)])


@edge("ze9", "After leaving its last channel, a client can use every command again, and `PING` returns `+PONG`.",
      "Decide by the number of channels: a client is in subscribed mode only while it has at least one. Replies to `PING` depend on this too.")
def _(e):
    e.start()
    c, ch = e.client(), word()
    sub(c, ch, 1)
    c.check("UNSUBSCRIBE", ch, to=["unsubscribe", ch, 0])
    c.check("SET", "k", "v", to=OK)
    c.check("PING", to=PONG)


# ==================== Sorted sets ====================
@edge("ct1", "`ZADD` on a string gets the `WRONGTYPE` error, and a score that isn't a number gets `ERR value is not a valid float`.",
      "Parse the score and check the type of the key before you change or create anything. `parse::<f64>()` fails for text, and then the reply is this error.")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("SET", k, "text", to=OK)
    c.check("ZADD", k, 1, "a", to=WRONG_TYPE)
    c.check("ZADD", "new-key", "high", "a", to=Error(b"ERR value is not a valid float"))
    c.check("GET", k, to="text")


@edge("lg6", "Scores are compared as numbers, including negative ones, and a member moves when its score changes.",
      "Store scores as `f64` and compare them with `total_cmp`. When a score changes, remove the old `(score, member)` pair before you add the new one.")
def _(e):
    e.start()
    c, k = e.client(), word()
    zadd(c, k, (9, "nine"), (10, "ten"), (-3.5, "minus"), (0, "zero"))
    for i, m in enumerate(("minus", "zero", "nine", "ten")):
        c.check("ZRANK", k, m, to=i)
    c.check("ZADD", k, 11, "minus", to=0)
    for i, m in enumerate(("zero", "nine", "ten", "minus")):
        c.check("ZRANK", k, m, to=i)


@edge("gd7", "Negative, tiny and large scores come back as they were written.",
      "Write the score with `format!(\"{}\", score)`. Don't round it, and don't use a fixed number of decimals.")
def _(e):
    e.start()
    c, k = e.client(), word()
    for s in ("-7.25", "0.001", "1234567.5", "0", "3663832614298053"):
        c.call("ZADD", k, s, "m")
        c.check("ZSCORE", k, "m", to=s)


@edge("sq7", "A removed member can be added again, and then counts as new.",
      "If you keep two structures, the map and the ordered set, remove the member from both.")
def _(e):
    e.start()
    c, k = e.client(), word()
    zadd(c, k, *FIVE)
    c.check("ZREM", k, "baz", to=1)
    c.check("ZCARD", k, to=4)
    c.check("ZSCORE", k, "baz", to=NIL)
    c.check("ZADD", k, 200, "baz", to=1)
    c.check("ZRANGE", k, 0, -1, to=ORDER[1:] + ["baz"])


# ==================== Bitmaps ====================
@edge("yf6", "Growing a string that was written with `SET` keeps its text. Offset 1,000,000 works.",
      "Work on the bytes that are stored already, and use `resize(index + 1, 0)` only if the string is too short.")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("SET", k, "ABC", to=OK)
    setbits(c, k, 39)
    c.check("GET", k, to=b"ABC\x00\x01")
    setbits(c, k, 1000000)
    c.check("STRLEN", k, to=125001)
    c.check("GETBIT", k, 1000000, to=1)


@edge("nx3", "Negative `start` and `end` count from the last byte.",
      "Add the length to negative numbers before you slice, as in `LRANGE`. Stop at the last byte if `end` is too large.")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("SET", k, b"\xff\x0f\x01", to=OK)
    for args, n in (((0, -1), 13), ((-1, -1), 1), ((-2, -1), 5), ((0, -2), 12), ((-50, 0), 8)):
        c.check("BITCOUNT", k, *args, to=n)


@edge("hv4", "Three sources at once. A missing key counts as all zeros, and the sources don't change.",
      "Loop over all of `cmd[3..]`. Use an empty slice for a missing key, and `unwrap_or(0)` past the end of a shorter one.")
def _(e):
    e.start()
    c, (x, y, z, d) = e.client(), words(4)
    for k, v in ((x, b"\xf0"), (y, b"\x3c"), (z, b"\x18")):
        c.check("SET", k, v, to=OK)
    c.check("BITOP", "AND", d, x, y, z, to=1)
    c.check("GET", d, to=b"\x10")
    c.check("BITOP", "AND", d, x, "missing-key", to=1)
    c.check("GET", d, to=b"\x00")
    c.check("GET", x, to=b"\xf0")


@edge("fr8", "Three sources of different lengths, and a result that replaces one of its own sources.",
      "Read all the sources first and work out the result completely. Store it under the destination key only after that.")
def _(e):
    e.start()
    c, (x, y, z) = e.client(), words(3)
    for k, v in ((x, b"\x80"), (y, b"\x01\x02"), (z, b"\x10\x00\x07")):
        c.check("SET", k, v, to=OK)
    c.check("BITOP", "OR", x, x, y, z, to=3)
    c.check("GET", x, to=b"\x91\x02\x07")


# ==================== Geospatial ====================
@edge("tn5", "Adding the same place again returns 0. A refused position isn't stored.",
      "Check the position before you store anything, and use the same function as `ZADD`, which returns 0 for a member that is there already.")
def _(e):
    e.start()
    c, k = e.client(), word()
    geoadd(c, k, ["Paris"])
    c.check("GEOADD", k, *PLACES["Paris"], "Paris", to=0)
    c.send("GEOADD", k, 200, 10, "bad")
    c.expect_error("ERR", "longitude")
    c.check("ZRANGE", k, 0, -1, to=["Paris"])


@edge("ek6", "The distance from a place to itself is 0. A missing place gives a null bulk string.",
      "Look up both members first, and reply `$-1\\r\\n` if either is missing. For the same place, `h` is 0 and so is the distance.")
def _(e):
    e.start()
    c, k = e.client(), word()
    geoadd(c, k, ["Paris"])
    ensure(number(c.call("GEODIST", k, "Paris", "Paris"), "The distance") == 0, "The distance from Paris to Paris should be 0.0000.")
    c.check("GEODIST", k, "Paris", "Atlantis", to=NIL)
    c.check("GEODIST", "missing-key", "Paris", "London", to=NIL)


@edge("rm9", "Radius in `mi` and `ft`. A missing key gives an empty array.",
      "Turn the radius into metres first: `m` is 1, `km` is 1000, `mi` is 1609.34 and `ft` is 0.3048. Return `*0\\r\\n` for a missing key.")
def _(e):
    e.start()
    c, k = e.client(), word()
    geoadd(c, k, ["Paris", "Munich"])
    c.check("GEOSEARCH", k, "FROMLONLAT", 2, 48, "BYRADIUS", 65, "mi", to=["Paris"])
    c.check("GEOSEARCH", k, "FROMLONLAT", 2, 48, "BYRADIUS", 55, "mi", to=[])
    c.check("GEOSEARCH", k, "FROMLONLAT", 2, 48, "BYRADIUS", 340000, "ft", to=["Paris"])
    c.check("GEOSEARCH", "missing-key", "FROMLONLAT", 2, 48, "BYRADIUS", 65, "km", to=[])


# ==================== Authentication ====================
@edge("hz3", "The right password with an unknown user name is refused with the same error.",
      "Check the user name as well as the password. Only `default` exists.")
def _(e):
    e.start()
    c, pw = e.client(), word()
    c.check("ACL", "SETUSER", "default", ">" + pw, to=OK)
    c.send("AUTH", "nobody", pw)
    c.expect_error("WRONGPASS")
    c.check("AUTH", "default", pw, to=OK)


@edge("nm2", "Another client that was connected before the password was set also stays logged in.",
      "Decide once, when a client connects, and remember it in its `Client` struct. Don't ask \"is a password set?\" for each command.")
def _(e):
    e.start()
    c, early = e.client("client 1"), e.client("client 2")
    early.check("PING", to=PONG)
    c.check("ACL", "SETUSER", "default", ">" + word(), to=OK)
    early.check("ACL", "WHOAMI", to="default")


@edge("ws7", "A refused `SET` changes nothing, and a client stays locked out after a wrong password.",
      "Check the login before anything else, and return right away with the error. Only a successful `AUTH` sets `authenticated` to true.")
def _(e):
    e.start()
    c, z, pw, k = e.client("client 1"), None, word(), word()
    c.check("SET", k, "old", to=OK)
    c.check("ACL", "SETUSER", "default", ">" + pw, to=OK)
    z = e.client("client 2")
    z.send("SET", k, "new")
    z.expect_error("NOAUTH")
    z.send("AUTH", "default", pw + "x")
    z.expect_error("WRONGPASS")
    z.send("GET", k)
    z.expect_error("NOAUTH")
    c.check("GET", k, to="old")
