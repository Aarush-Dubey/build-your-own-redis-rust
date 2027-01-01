"""One check per stage, keyed by the stage's short id. Values are random on purpose."""
import hashlib, math, os, random, re, socket, struct, threading, time
from wire import *

CHECKS = {}


def stage(slug):
    def add(fn):
        CHECKS[slug] = fn
        return fn
    return add


def ensure(cond, msg):
    if not cond:
        raise Fail(msg)


# ==================== Basics ====================
@stage("jm1")
def _(e):
    e.start()
    e.client()


@stage("rg2")
def _(e):
    e.start()
    e.client().check("PING", to=PONG)


@stage("wy1")
def _(e):
    e.start()
    c = e.client()
    for _ in range(3):
        c.check("PING", to=PONG)


@stage("zu2")
def _(e):
    e.start()
    one, two, three = (e.client("client %d" % i) for i in (1, 2, 3))
    for c in (two, one, three, two, one):
        c.check("PING", to=PONG)


@stage("qq0")
def _(e):
    e.start()
    c = e.client()
    c.check("ECHO", (w := word()), to=w)
    c.check("echo", (w := "two words " + word()), to=w)


@stage("la7")
def _(e):
    e.start()
    c, (k1, k2, v1, v2, v3) = e.client(), words(5)
    c.check("SET", k1, v1, to=OK)
    c.check("SET", k2, v2, to=OK)
    c.check("GET", k1, to=v1)
    e.client("client 2").check("GET", k2, to=v2)
    c.check("SET", k1, v3, to=OK)
    c.check("GET", k1, to=v3)
    c.check("GET", "missing-key", to=NIL)


@stage("yz1")
def _(e):
    e.start()
    c, (k1, k2, v1, v2) = e.client(), words(4)
    c.check("SET", k1, v1, "PX", 100, to=OK)
    c.check("SET", k2, v2, "ex", 100, to=OK)
    c.check("GET", k1, to=v1)
    e.log.append("tester  waits 0.2 seconds")
    time.sleep(0.2)
    c.check("GET", k1, to=NIL)
    c.check("GET", k2, to=v2)


# ==================== Lists ====================
@stage("mh6")
def _(e):
    e.start()
    e.client().check("RPUSH", word(), word(), to=1)


@stage("tn7")
def _(e):
    e.start()
    c, k = e.client(), word()
    for i in range(1, 4):
        c.check("RPUSH", k, word(), to=i)


@stage("lx4")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("RPUSH", k, *words(3), to=3)
    c.check("RPUSH", k, *words(2), to=5)


@stage("sf6")
def _(e):
    e.start()
    c, k, v = e.client(), word(), words(5)
    c.check("RPUSH", k, *v, to=5)
    for lo, hi in ((0, 1), (0, 2), (2, 4), (1, 1)):
        c.check("LRANGE", k, lo, hi, to=v[lo:hi + 1])
    c.check("LRANGE", k, 2, 50, to=v[2:])
    c.check("LRANGE", k, 5, 9, to=[])
    c.check("LRANGE", k, 3, 1, to=[])
    c.check("LRANGE", "missing-key", 0, 1, to=[])


@stage("ri1")
def _(e):
    e.start()
    c, k, v = e.client(), word(), words(5)
    c.check("RPUSH", k, *v, to=5)
    c.check("LRANGE", k, 2, -1, to=v[2:])
    c.check("LRANGE", k, -2, -1, to=v[-2:])
    c.check("LRANGE", k, 0, -3, to=v[:3])
    c.check("LRANGE", k, -50, 1, to=v[:2])
    c.check("LRANGE", k, -1, -2, to=[])


@stage("gu5")
def _(e):
    e.start()
    c, k, (x, y, z) = e.client(), word(), words(3)
    c.check("LPUSH", k, z, to=1)
    c.check("LPUSH", k, y, x, to=3)
    c.check("LRANGE", k, 0, -1, to=[x, y, z])


@stage("fv6")
def _(e):
    e.start()
    c, k, n = e.client(), word(), random.randint(3, 8)
    c.check("RPUSH", k, *words(n), to=n)
    c.check("LLEN", k, to=n)
    c.check("LLEN", "missing-key", to=0)


@stage("ef1")
def _(e):
    e.start()
    c, k, v = e.client(), word(), words(4)
    c.check("RPUSH", k, *v, to=4)
    c.check("LPOP", k, to=v[0])
    c.check("LRANGE", k, 0, -1, to=v[1:])
    c.check("LPOP", "missing-key", to=NIL)


@stage("jp1")
def _(e):
    e.start()
    c, k, v = e.client(), word(), words(6)
    c.check("RPUSH", k, *v, to=6)
    c.check("LPOP", k, 2, to=v[:2])
    c.check("LRANGE", k, 0, -1, to=v[2:])
    c.check("LPOP", k, 50, to=v[2:])
    c.check("LRANGE", k, 0, -1, to=[])


@stage("ec3")
def _(e):
    e.start()
    (k1, k2, v1, v2, v3) = words(5)
    pusher = e.client("pusher")
    one, two = e.client("client 1"), e.client("client 2")
    one.send("BLPOP", k1, 0)
    one.expect_silence(0.2, "BLPOP must wait while the list is empty.")
    pusher.check("RPUSH", k1, v1, to=1)
    one.expect([k1, v1])
    one.send("BLPOP", k2, 0)
    time.sleep(0.1)
    two.send("BLPOP", k2, 0)
    time.sleep(0.1)
    pusher.check("RPUSH", k2, v2, to=1)
    one.expect([k2, v2])
    two.expect_silence(0.1, "Only the client that waited longest should get the element.")
    pusher.check("RPUSH", k2, v3, to=1)
    two.expect([k2, v3])
    pusher.check("LLEN", k2, to=0)


@stage("xj7")
def _(e):
    e.start()
    c, other, (k, v) = e.client("client 1"), e.client("client 2"), words(2)
    c.send("BLPOP", k, 0.3)
    c.expect_silence(0.2, "BLPOP replied before its timeout of 0.3 seconds.")
    c.expect(NIL_ARRAY)
    c.send("BLPOP", k, 1.5)
    time.sleep(0.1)
    other.check("RPUSH", k, v, to=1)
    c.expect([k, v], timeout=0.5)


# ==================== Streams ====================
TOO_SMALL = Error(b"ERR The ID specified in XADD is equal or smaller than the target stream top item")
ZERO_ID = Error(b"ERR The ID specified in XADD must be greater than 0-0")


@stage("cc3")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("SET", k, word(), to=OK)
    c.check("TYPE", k, to=Simple(b"string"))
    c.check("TYPE", "missing-key", to=Simple(b"none"))


@stage("cf6")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("XADD", k, "0-1", "foo", word(), to="0-1")
    c.check("TYPE", k, to=Simple(b"stream"))


@stage("hq8")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("XADD", k, "1-1", "foo", "bar", to="1-1")
    c.check("XADD", k, "1-2", "bar", "baz", to="1-2")
    c.check("XADD", k, "1-2", "baz", "foo", to=TOO_SMALL)
    c.check("XADD", k, "0-3", "baz", "foo", to=TOO_SMALL)
    c.check("XADD", k, "0-0", "baz", "foo", to=ZERO_ID)
    c.check("XADD", k, "2-0", "baz", "foo", to="2-0")


@stage("yh3")
def _(e):
    e.start()
    c, k, t = e.client(), word(), random.randint(2, 9)
    c.check("XADD", k, "0-*", "foo", "bar", to="0-1")
    c.check("XADD", k, "%d-*" % t, "foo", "bar", to="%d-0" % t)
    c.check("XADD", k, "%d-*" % t, "bar", "baz", to="%d-1" % t)
    c.check("XADD", k, "1-*", "bar", "baz", to=TOO_SMALL)


@stage("xu6")
def _(e):
    e.start()
    c, k, ids = e.client(), word(), []
    for _ in range(2):
        got = c.call("XADD", k, "*", "foo", "bar")
        ensure(type(got) is bytes and re.fullmatch(rb"\d+-\d+", got), "Expected a bulk string like 1526919030474-0.\n  got  " + show(encode(got)))
        ids.append(tuple(map(int, got.split(b"-"))))
        ensure(abs(ids[-1][0] - time.time() * 1000) < 5000, "The first half of the ID should be the current Unix time in milliseconds.\n  got  " + show(encode(got)))
    ensure(ids[0][1] == 0, "The first entry of a millisecond should have sequence number 0.")
    ensure(ids[1] > ids[0], "Each new ID must be larger than the previous one.")


def fill(c, k, n=3):
    """Add entries 0-1..0-n and return them as XRANGE would."""
    out = []
    for i in range(1, n + 1):
        f, v = words(2)
        c.check("XADD", k, "0-%d" % i, f, v, to="0-%d" % i)
        out.append(["0-%d" % i, [f, v]])
    return out


@stage("zx1")
def _(e):
    e.start()
    c, k = e.client(), word()
    x = fill(c, k, 4)
    c.check("XRANGE", k, "0-2", "0-3", to=x[1:3])
    c.check("XRANGE", k, "0-3", "0-9", to=x[2:])


@stage("yp1")
def _(e):
    e.start()
    c, k = e.client(), word()
    x = fill(c, k, 4)
    c.check("XRANGE", k, "-", "0-3", to=x[:3])


@stage("fs1")
def _(e):
    e.start()
    c, k = e.client(), word()
    x = fill(c, k, 4)
    c.check("XRANGE", k, "0-2", "+", to=x[1:])
    c.check("XRANGE", k, "-", "+", to=x)


@stage("um0")
def _(e):
    e.start()
    c, k = e.client(), word()
    x = fill(c, k, 3)
    c.check("XREAD", "STREAMS", k, "0-0", to=[[k, x]])
    c.check("XREAD", "STREAMS", k, "0-2", to=[[k, x[2:]]])


@stage("ru9")
def _(e):
    e.start()
    c, (k1, k2) = e.client(), words(2)
    x, y = fill(c, k1, 1), fill(c, k2, 2)
    c.check("XREAD", "streams", k1, k2, "0-0", "0-1", to=[[k1, x], [k2, y[1:]]])


@stage("bs1")
def _(e):
    e.start()
    c, other, k = e.client("client 1"), e.client("client 2"), word()
    fill(c, k, 1)
    c.send("XREAD", "BLOCK", 1000, "streams", k, "0-1")
    c.expect_silence(0.3, "XREAD BLOCK must wait when there is nothing new.")
    other.check("XADD", k, "0-2", "temperature", "95", to="0-2")
    c.expect([[k, [["0-2", ["temperature", "95"]]]]], timeout=0.6)
    c.send("XREAD", "BLOCK", 500, "streams", k, "0-2")
    c.expect_silence(0.4, "XREAD BLOCK 500 replied before 500 ms had passed.")
    c.expect(NIL_ARRAY)


@stage("hw1")
def _(e):
    e.start()
    c, other, k = e.client("client 1"), e.client("client 2"), word()
    fill(c, k, 1)
    c.send("XREAD", "BLOCK", 0, "streams", k, "0-1")
    c.expect_silence(1.0, "BLOCK 0 means wait forever, but a reply arrived.")
    other.check("XADD", k, "0-2", "temperature", "95", to="0-2")
    c.expect([[k, [["0-2", ["temperature", "95"]]]]])


@stage("xu1")
def _(e):
    e.start()
    c, other, k = e.client("client 1"), e.client("client 2"), word()
    fill(c, k, 1)
    c.send("XREAD", "BLOCK", 0, "streams", k, "$")
    c.expect_silence(0.3, "With $ only entries added after the command count.")
    other.check("XADD", k, "0-2", "temperature", "95", to="0-2")
    c.expect([[k, [["0-2", ["temperature", "95"]]]]])
    c.check("XREAD", "BLOCK", 300, "streams", k, "$", to=NIL_ARRAY)


# ==================== Transactions ====================
NOT_INT = Error(b"ERR value is not an integer or out of range")


@stage("si4")
def _(e):
    e.start()
    c, k, n = e.client(), word(), random.randint(5, 90)
    c.check("SET", k, n, to=OK)
    c.check("INCR", k, to=n + 1)
    c.check("INCR", k, to=n + 2)
    c.check("GET", k, to=str(n + 2))


@stage("lz8")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("INCR", k, to=1)
    c.check("INCR", k, to=2)
    c.check("GET", k, to="2")


@stage("mk1")
def _(e):
    e.start()
    c, k, v = e.client(), word(), word()
    c.check("SET", k, v, to=OK)
    c.check("INCR", k, to=NOT_INT)
    c.check("GET", k, to=v)


@stage("pn0")
def _(e):
    e.start()
    e.client().check("MULTI", to=OK)


@stage("lo4")
def _(e):
    e.start()
    e.client().check("EXEC", to=Error(b"ERR EXEC without MULTI"))


@stage("we1")
def _(e):
    e.start()
    c = e.client()
    c.check("MULTI", to=OK)
    c.check("EXEC", to=[])
    c.check("EXEC", to=Error(b"ERR EXEC without MULTI"))


@stage("rs9")
def _(e):
    e.start()
    c, other, k = e.client("client 1"), e.client("client 2"), word()
    c.check("MULTI", to=OK)
    c.check("SET", k, 41, to=QUEUED)
    c.check("INCR", k, to=QUEUED)
    other.check("GET", k, to=NIL)


@stage("fy6")
def _(e):
    e.start()
    c, other, (k1, k2) = e.client("client 1"), e.client("client 2"), words(2)
    n = random.randint(5, 90)
    c.check("MULTI", to=OK)
    for cmd in (("SET", k1, n), ("INCR", k1), ("INCR", k2), ("GET", k2)):
        c.check(*cmd, to=QUEUED)
    c.check("EXEC", to=[OK, n + 1, 1, "1"])
    other.check("GET", k1, to=str(n + 1))


@stage("rl9")
def _(e):
    e.start()
    c, k, n = e.client(), word(), random.randint(5, 90)
    c.check("SET", k, n, to=OK)
    c.check("MULTI", to=OK)
    c.check("SET", k, 1000, to=QUEUED)
    c.check("INCR", k, to=QUEUED)
    c.check("DISCARD", to=OK)
    c.check("GET", k, to=str(n))
    c.check("DISCARD", to=Error(b"ERR DISCARD without MULTI"))


@stage("sg9")
def _(e):
    e.start()
    c, (k1, k2, v) = e.client(), words(3)
    c.check("SET", k1, v, to=OK)
    c.check("SET", k2, 41, to=OK)
    c.check("MULTI", to=OK)
    c.check("INCR", k1, to=QUEUED)
    c.check("INCR", k2, to=QUEUED)
    c.check("EXEC", to=[NOT_INT, 42])
    c.check("GET", k1, to=v)
    c.check("GET", k2, to="42")


@stage("jf8")
def _(e):
    e.start()
    cs, (k1, k2) = [e.client("client %d" % i) for i in (1, 2, 3)], words(2)
    for i, c in enumerate(cs):
        c.check("SET", k2, 7, to=OK)
        c.check("INCR", k1, to=i + 1)
    for c in cs:
        c.check("MULTI", to=OK)
        for k in (k1, k2):
            c.check("INCR", k, to=QUEUED)
    for i, c in enumerate(cs):
        c.check("EXEC", to=[4 + i, 8 + i])


# ==================== Optimistic locking ====================
def pair(e):
    e.start()
    return e.client("client 1"), e.client("client 2")


@stage("jb7")
def _(e):
    e.start()
    e.client().check("WATCH", word(), to=OK)


@stage("jq9")
def _(e):
    e.start()
    c = e.client()
    c.check("MULTI", to=OK)
    c.send("WATCH", word())
    c.expect_error("ERR", "WATCH", "inside MULTI", "not allowed")


@stage("mh8")
def _(e):
    a, z = pair(e)
    k1, k2, k3, k4 = words(4)
    a.check("SET", k1, 100, to=OK)
    a.check("SET", k2, 200, to=OK)
    a.check("WATCH", k1, to=OK)
    a.check("MULTI", to=OK)
    a.check("SET", k2, 300, to=QUEUED)
    z.check("SET", k1, 200, to=OK)
    a.check("EXEC", to=NIL_ARRAY)
    a.check("GET", k2, to="200")
    a, z = e.client("client 3"), e.client("client 4")
    a.check("SET", k3, 100, to=OK)
    a.check("SET", k4, 200, to=OK)
    a.check("WATCH", k3, to=OK)
    a.check("MULTI", to=OK)
    a.check("SET", k4, 400, to=QUEUED)
    z.check("SET", k4, 300, to=OK)
    a.check("EXEC", to=[OK])
    z.check("GET", k4, to="400")


@stage("fp0")
def _(e):
    for touched in (0, 1):
        if touched == 0:
            a, z = pair(e)
        ks = words(2)
        for k in ks:
            a.check("SET", k, 100, to=OK)
        a.check("WATCH", *ks, to=OK)
        a.check("MULTI", to=OK)
        a.check("SET", ks[1 - touched], 300, to=QUEUED)
        z.check("SET", ks[touched], 200, to=OK)
        a.check("EXEC", to=NIL_ARRAY)
        z.check("GET", ks[1 - touched], to="100")


@stage("uo9")
def _(e):
    a, z = pair(e)
    k = word()
    a.check("WATCH", k, to=OK)
    z.check("SET", k, 200, to=OK)
    a.check("MULTI", to=OK)
    a.check("SET", k, 300, to=QUEUED)
    a.check("EXEC", to=NIL_ARRAY)
    a.check("GET", k, to="200")


@stage("bn1")
def _(e):
    a, z = pair(e)
    k1, k2 = words(2)
    a.check("SET", k1, 100, to=OK)
    a.check("SET", k2, 200, to=OK)
    a.check("WATCH", k1, k2, to=OK)
    z.check("SET", k1, 200, to=OK)
    a.check("UNWATCH", to=OK)
    a.check("MULTI", to=OK)
    a.check("SET", k1, 400, to=QUEUED)
    a.check("EXEC", to=[OK])
    z.check("GET", k1, to="400")


@stage("fn4")
def _(e):
    a, z = pair(e)
    k1, k2 = words(2)
    a.check("SET", k1, 100, to=OK)
    a.check("SET", k2, 200, to=OK)
    a.check("WATCH", k1, to=OK)
    a.check("MULTI", to=OK)
    a.check("SET", k2, 300, to=QUEUED)
    z.check("SET", k1, 200, to=OK)
    a.check("EXEC", to=NIL_ARRAY)
    a.check("MULTI", to=OK)
    a.check("SET", k2, 300, to=QUEUED)
    a.check("EXEC", to=[OK])
    z.check("GET", k2, to="300")


@stage("hq1")
def _(e):
    a, z = pair(e)
    k1, k2 = words(2)
    a.check("SET", k1, 100, to=OK)
    a.check("SET", k2, 200, to=OK)
    a.check("WATCH", k1, k2, to=OK)
    a.check("MULTI", to=OK)
    a.check("SET", k2, 300, to=QUEUED)
    z.check("SET", k1, 400, to=OK)
    a.check("DISCARD", to=OK)
    a.check("MULTI", to=OK)
    a.check("SET", k2, 300, to=QUEUED)
    a.check("EXEC", to=[OK])
    z.check("GET", k2, to="300")


# ==================== Replication ====================
REPL_ID = "8371b4fb1155b71f4a04d3e1bc3e18c4a990aeeb"


def info(c):
    got = c.call("INFO", "replication")
    ensure(type(got) is bytes, "INFO should reply with a bulk string.\n  got  " + show(encode(got)))
    return dict(l.split(":", 1) for l in got.decode(errors="replace").splitlines() if ":" in l)


def want_field(fields, name, want):
    ensure(fields.get(name) == want, "INFO replication should contain the line %s:%s.\n  got  %s" % (name, want, fields.get(name, "no such line")))


class Master:
    """Pretends to be a Redis master that your server connects to as a replica."""

    def __init__(self, e):
        self.e, self.sock = e, socket.socket()
        self.sock.bind((HOST, 0))
        self.sock.listen(5)
        self.port = self.sock.getsockname()[1]
        e.cleanup.append(self.sock.close)

    def start_replica(self, wait=False):
        self.replica_port = free_port()
        self.e.start("--replicaof", "127.0.0.1 %d" % self.port, port=self.replica_port, wait=wait)

    def accept(self):
        self.sock.settimeout(5)
        try:
            sock, _ = self.sock.accept()
        except OSError:
            raise Fail("Your replica did not connect to the master on port %d." % self.port)
        sock.settimeout(None)
        self.conn = Conn(sock, self.e.log, "master")
        self.e.conns.append(self.conn)
        return self.conn

    def expect_cmd(self, *want):
        got = self.conn.read(3, "your replica to send " + " ".join(want))
        ensure(isinstance(got, list) and all(type(x) is bytes for x in got), "Your replica must send commands as arrays of bulk strings.\n  got  " + show(encode(got)))
        have = [x.decode(errors="replace") for x in got]
        if want == ("REPLCONF", "capa", "psync2"):
            good = have[0].upper() == "REPLCONF" and "capa" in have and "psync2" in have
        else:
            good = [have[0].upper()] + have[1:] == list(want)
        ensure(good, "Your replica sent the wrong command.\n  expected  %s\n  got       %s" % (" ".join(want), " ".join(have)))

    def handshake(self, upto=4):
        self.accept()
        self.expect_cmd("PING")
        self.conn.raw_send(b"+PONG\r\n")
        if upto == 1:
            return
        self.expect_cmd("REPLCONF", "listening-port", str(self.replica_port))
        self.conn.raw_send(b"+OK\r\n")
        self.expect_cmd("REPLCONF", "capa", "psync2")
        self.conn.raw_send(b"+OK\r\n")
        if upto == 3:
            return
        self.expect_cmd("PSYNC", "?", "-1")
        self.conn.raw_send(b"+FULLRESYNC %s 0\r\n" % REPL_ID.encode())

    def send_rdb(self, then=b""):
        data = rdb([])
        self.conn.raw_send(b"$%d\r\n" % len(data) + data + then, "an empty RDB file" + (" and, in the same packet, " + show(then) if then else ""))


@stage("bw1")
def _(e):
    e.start(port=free_port())
    e.client()


@stage("ye5")
def _(e):
    e.start(port=free_port())
    want_field(info(e.client()), "role", "master")


@stage("hc6")
def _(e):
    m = Master(e)
    m.start_replica()

    def serve():  # answer politely if your server already connects to its master
        try:
            m.handshake()
            m.send_rdb()
        except (Fail, OSError):
            pass
    threading.Thread(target=serve, daemon=True).start()
    e.wait_ready(e.procs[0])
    want_field(info(e.client()), "role", "slave")


@stage("xc1")
def _(e):
    e.start()
    f = info(e.client())
    want_field(f, "role", "master")
    want_field(f, "master_repl_offset", "0")
    ensure(re.fullmatch(r"[0-9a-zA-Z]{40}", f.get("master_replid", "")), "master_replid should be 40 letters and digits.\n  got  %s" % f.get("master_replid", "no such line"))


@stage("gl7")
def _(e):
    m = Master(e)
    m.start_replica()
    m.handshake(1)


@stage("eh4")
def _(e):
    m = Master(e)
    m.start_replica()
    m.handshake(3)


@stage("ju6")
def _(e):
    m = Master(e)
    m.start_replica()
    m.handshake(4)


class Replica:
    """Pretends to be a replica that connects to your server."""

    def __init__(self, e, name="replica", upto=5):
        self.e, self.c, self.acks, self.offset, self.seen = e, e.client(name), False, 0, []
        c = self.c
        c.check("PING", to=PONG)
        c.check("REPLCONF", "listening-port", free_port(), to=OK)
        c.check("REPLCONF", "capa", "psync2", to=OK)
        if upto < 4:
            return
        c.send("PSYNC", "?", "-1")
        got = c.read()
        ensure(isinstance(got, Simple) and re.fullmatch(rb"FULLRESYNC [0-9a-zA-Z]{40} 0", got), "PSYNC should reply +FULLRESYNC <40-character id> 0.\n  got  " + show(encode(got)))
        if upto < 5:
            return
        data = c.read_rdb()
        ensure(data.startswith(b"REDIS"), "An RDB file starts with the bytes REDIS.\n  got  " + show(data[:20]))
        c.consumed = 0

    def next_write(self):
        """Next propagated command, skipping the housekeeping a real Redis master sends."""
        while True:
            before = self.c.consumed
            got = self.c.read(what="a command from the master on the replication connection")
            ensure(isinstance(got, list), "Propagated commands must be RESP arrays.\n  got  " + show(encode(got)))
            if got and bytes(got[0]).upper() in (b"SELECT", b"PING"):
                continue
            if got and bytes(got[0]).upper() == b"REPLCONF":
                if self.acks:
                    self.c.send("REPLCONF", "ACK", before)
                continue
            return got

    def expect_write(self, *args):
        got = self.next_write()
        ensure(same(got, val([str(a) for a in args])), "The replica received the wrong command.\n  expected  %s\n  got       %s" % (show(command(*args)), show(encode(got))))

    def serve(self):
        """Read in the background, answering GETACK only while self.acks is True."""
        def loop():
            try:
                while True:
                    before = self.c.consumed
                    got = self.c.read(30)
                    if isinstance(got, list) and got and bytes(got[0]).upper() == b"REPLCONF" and self.acks:
                        self.c.send("REPLCONF", "ACK", before)
            except (Fail, OSError, ValueError):
                pass
        threading.Thread(target=loop, daemon=True).start()
        return self


@stage("fj0")
def _(e):
    e.start(port=free_port())
    Replica(e, upto=3)


@stage("vm3")
def _(e):
    e.start(port=free_port())
    Replica(e, upto=4)


@stage("cf8")
def _(e):
    e.start(port=free_port())
    Replica(e)


@stage("zn8")
def _(e):
    e.start(port=free_port())
    r, c, ks = Replica(e), e.client(), words(3)
    for i, k in enumerate(ks):
        c.check("SET", k, i, to=OK)
    c.check("GET", ks[0], to="0")
    for i, k in enumerate(ks):
        r.expect_write("SET", k, i)


@stage("hd5")
def _(e):
    e.start(port=free_port())
    rs, ks = [Replica(e, "replica %d" % i) for i in (1, 2, 3)], words(3)
    c = e.client()
    for i, k in enumerate(ks):
        c.check("SET", k, i, to=OK)
    for r in rs:
        for i, k in enumerate(ks):
            r.expect_write("SET", k, i)


@stage("yg4")
def _(e):
    m, ks = Master(e), words(3)
    m.start_replica()
    m.handshake()
    m.send_rdb(then=command("SET", ks[0], 1))
    m.conn.raw_send(command("SET", ks[1], 2) + command("SET", ks[2], 3))
    e.wait_ready(e.procs[0])
    c = e.client()
    for i, k in enumerate(ks):
        deadline = time.time() + 1.5
        while c.call("GET", k) != str(i + 1).encode():
            ensure(time.time() < deadline, "The replica never applied SET %s %d from its master." % (k, i + 1))
            time.sleep(0.1)
    m.conn.expect_silence(0.1, "A replica must not reply to commands its master propagates.")


@stage("xv6")
def _(e):
    m = Master(e)
    m.start_replica()
    m.handshake()
    m.send_rdb()
    m.conn.check("REPLCONF", "GETACK", "*", to=["REPLCONF", "ACK", "0"])


@stage("yd3")
def _(e):
    m, total = Master(e), 0
    m.start_replica()
    m.handshake()
    m.send_rdb()
    for batch in ([], [("PING",)], [("SET", word(), 1), ("SET", word(), 2)]):
        for cmd in batch:
            m.conn.send(*cmd)
            total += len(command(*cmd))
        m.conn.check("REPLCONF", "GETACK", "*", to=["REPLCONF", "ACK", str(total)])
        total += len(command("REPLCONF", "GETACK", "*"))


@stage("my8")
def _(e):
    e.start()
    e.client().check("WAIT", 0, 60000, to=0)


@stage("tu8")
def _(e):
    e.start(port=free_port())
    n = random.randint(3, 6)
    for i in range(n):
        r = Replica(e, "replica %d" % (i + 1))
        r.acks = True
        r.serve()
    c = e.client()
    for ask in (n - 2, n, n + 2):
        c.check("WAIT", ask, 500, to=n)


@stage("na2")
def _(e):
    e.start(port=free_port())
    rs = [Replica(e, "replica %d" % i).serve() for i in (1, 2, 3)]
    c = e.client()
    c.check("SET", word(), 123, to=OK)
    rs[0].acks = True
    c.check("WAIT", 1, 500, to=1)
    c.check("SET", word(), 456, to=OK)
    rs[1].acks = True
    c.check("WAIT", 3, 500, to=2)
    c.check("SET", word(), 789, to=OK)
    rs[2].acks = True
    c.check("WAIT", 3, 2000, to=3, timeout=1.5)


# ==================== RDB persistence ====================
def rdb(entries):
    """Build an RDB file. entries: (key, value, expiry) with expiry None, ("ms", n) or ("s", n)."""
    def size(n):
        return bytes([n]) if n < 64 else struct.pack(">H", 0x4000 | n) if n < 16384 else b"\x80" + struct.pack(">I", n)

    def s(x):
        if isinstance(x, int):  # stored as a number of 1, 2 or 4 bytes
            code, form = next((i, f) for i, (f, top) in enumerate((("<b", 1 << 7), ("<h", 1 << 15), ("<i", 1 << 31))) if -top <= x < top)
            return bytes([0xC0 + code]) + struct.pack(form, x)
        return size(len(b(x))) + b(x)
    out = b"REDIS0011" + b"\xfa" + s("redis-ver") + s("7.2.0") + b"\xfa" + s("redis-bits") + b"\xc0\x40"
    if entries:
        out += b"\xfe\x00\xfb" + size(len(entries)) + size(sum(1 for x in entries if x[2]))
        parts = []
        for k, v, exp in entries:
            if exp:
                parts.append(b"\xfc" + struct.pack("<Q", exp[1]) if exp[0] == "ms" else b"\xfd" + struct.pack("<I", exp[1]))
            parts.append(b"\x00" + s(k) + s(v))
        out += b"".join(parts)
    return out + b"\xff" + b"\x00" * 8


def start_rdb(e, entries):
    d, name = e.folder("rdb"), word() + ".rdb"
    with open(os.path.join(d, name), "wb") as f:
        f.write(rdb(entries))
    e.log.append("tester  writes %s with %d key(s)" % (name, len(entries)))
    e.start("--dir", d, "--dbfilename", name)
    return e.client()


def expect_keys(c, ks):
    got = c.call("KEYS", "*")
    ensure(isinstance(got, list) and sorted(map(repr, got)) == sorted(repr(k.encode()) for k in ks), "KEYS * should list every key (any order).\n  expected  %s\n  got       %s" % (show(encode(val(ks))), show(encode(got))))


@stage("zg5")
def _(e):
    d, name = e.folder("rdb"), word() + ".rdb"
    e.start("--dir", d, "--dbfilename", name)
    c = e.client()
    c.check("CONFIG", "GET", "dir", to=["dir", d])
    c.check("CONFIG", "GET", "dbfilename", to=["dbfilename", name])


@stage("jz6")
def _(e):
    k, v = words(2)
    expect_keys(start_rdb(e, [(k, v, None)]), [k])


@stage("gc6")
def _(e):
    k, v = words(2)
    start_rdb(e, [(k, v, None)]).check("GET", k, to=v)


@stage("jw4")
def _(e):
    ks = words(random.randint(3, 5))
    expect_keys(start_rdb(e, [(k, word(), None) for k in ks]), ks)


@stage("dq3")
def _(e):
    data = [(k, word(), None) for k in words(4)] + [("long-value", "x" * 200, None)]
    c = start_rdb(e, data)
    for k, v, _ in data:
        c.check("GET", k, to=v)


@stage("sm4")
def _(e):
    k, v = words(4), words(4)
    now = time.time()
    c = start_rdb(e, [
        (k[0], v[0], None), (k[1], v[1], ("ms", 1640995200000)),
        (k[2], v[2], ("ms", int(now * 1000) + 3600_000)), (k[3], v[3], ("s", int(now) + 3600))])
    c.check("GET", k[0], to=v[0])
    c.check("GET", k[1], to=NIL)
    c.check("GET", k[2], to=v[2])
    c.check("GET", k[3], to=v[3])


# ==================== AOF persistence ====================
class Aof:
    def __init__(self, e, existing=None, *flags):
        self.e, self.dir = e, e.folder("data")
        self.sub, self.name = "aof-" + word(), word() + ".aof"
        self.path = os.path.join(self.dir, self.sub)
        self.file = self.name + ".1.incr.aof"
        if existing is not None:
            os.mkdir(self.path)
            self.file = "other-" + word() + ".aof.1.incr.aof"
            with open(os.path.join(self.path, self.file), "wb") as f:
                f.write(existing)
            with open(os.path.join(self.path, self.name + ".manifest"), "w") as f:
                f.write("file %s seq 1 type i\n" % self.file)
            e.log.append("tester  writes %s.manifest naming %s (%d bytes)" % (self.name, self.file, len(existing)))
        self.flags = ("--dir", self.dir, "--appendonly", "yes", "--appenddirname", self.sub, "--appendfilename", self.name) + flags
        e.start(*self.flags)

    def restart(self):
        self.e.kill()
        self.e.start(*self.flags)

    def read(self, name):
        path = os.path.join(self.path, name)
        ensure(os.path.isfile(path), "The file %s does not exist.\n  %s contains: %s" % (path, self.path, ", ".join(sorted(os.listdir(self.path))) if os.path.isdir(self.path) else "(no such directory)"))
        with open(path, "rb") as f:
            return f.read()

    def expect_log(self, *cmds):
        raw = self.read(self.file)
        try:
            got = decode_all(raw)
        except Incomplete:
            raise Fail("%s ends in the middle of a command.\n  got  %s" % (self.file, show(raw)))
        got = [x for x in got if not (isinstance(x, list) and x and bytes(x[0]).upper() == b"SELECT")]
        want = [val([str(a) for a in c]) for c in cmds]
        ensure(same(got, want), "%s has the wrong content.\n  expected  %s\n  got       %s" % (self.file, show(b"".join(map(encode, want))), show(raw)))


def config(c, **want):
    for k, v in want.items():
        c.check("CONFIG", "GET", k, to=[k, v])


@stage("uj3")
def _(e):
    e.start()
    config(e.client(), dir=e.cwd, appendonly="no", appenddirname="appendonlydir", appendfilename="appendonly.aof", appendfsync="everysec")


@stage("vd9")
def _(e):
    d, sub, name = e.folder("data"), "aof-" + word(), word() + ".aof"
    e.start("--dir", d, "--appendonly", "yes", "--appenddirname", sub, "--appendfilename", name, "--appendfsync", "always")
    config(e.client(), dir=d, appendonly="yes", appenddirname=sub, appendfilename=name, appendfsync="always")


@stage("fm0")
def _(e):
    a = Aof(e)
    ensure(os.path.isdir(a.path), "The directory %s should exist once the server is up." % a.path)


@stage("dw4")
def _(e):
    a = Aof(e)
    ensure(a.read(a.file) == b"", "%s should be empty at startup." % a.file)


@stage("pb9")
def _(e):
    a = Aof(e)
    a.read(a.file)
    text = a.read(a.name + ".manifest").decode(errors="replace")
    want = "file %s seq 1 type i" % a.file
    ensure(want in text.splitlines(), "The manifest should contain this line.\n  expected  %s\n  got       %s" % (want, text.strip() or "(empty file)"))


@stage("dc8")
def _(e):
    a, (k, v) = Aof(e, b"", "--appendfsync", "always"), words(2)
    e.client().check("SET", k, v, to=OK)
    a.expect_log(("SET", k, v))


@stage("fi1")
def _(e):
    a, c, log = Aof(e, b"", "--appendfsync", "always"), e.client(), []
    for k in words(3):
        log.append(("SET", k, word()))
        c.check(*log[-1], to=OK)
        a.expect_log(*log)


@stage("ep6")
def _(e):
    a, c, (k1, k2, v1, v2) = Aof(e, None, "--appendfsync", "always"), e.client(), words(4)
    c.check("PING", to=PONG)
    c.check("SET", k1, v1, to=OK)
    c.check("GET", k1, to=v1)
    c.check("ECHO", v2, to=v2)
    config(c, appendonly="yes")
    c.check("SET", k2, v2, to=OK)
    c.check("GET", "missing-key", to=NIL)
    a.expect_log(("SET", k1, v1), ("SET", k2, v2))


@stage("xz2")
def _(e):
    k, v = words(2)
    a = Aof(e, command("SET", k, v))
    e.client().check("GET", k, to=v)
    a.expect_log(("SET", k, v))


@stage("kn2")
def _(e):
    cmds = [("SET", k, word()) for k in words(4)]
    cmds.append(("SET", cmds[0][1], word()))
    a, c = Aof(e, b"".join(command(*x) for x in cmds)), e.client()
    for k, v in {x[1]: x[2] for x in cmds}.items():
        c.check("GET", k, to=v)
    a.expect_log(*cmds)


# ==================== Pub/Sub ====================
def sub(c, ch, n):
    c.check("SUBSCRIBE", ch, to=["subscribe", ch, n])


@stage("mx3")
def _(e):
    e.start()
    sub(e.client(), word(), 1)


@stage("zc8")
def _(e):
    e.start()
    x, y = words(2)
    for i in (1, 2):
        c = e.client("client %d" % i)
        sub(c, x, 1)
        sub(c, y, 2)
        sub(c, y, 2)


@stage("aw8")
def _(e):
    e.start()
    c, other, (x, y) = e.client("client 1"), e.client("client 2"), words(2)
    sub(c, x, 1)
    for cmd in (("SET", "k", "v"), ("GET", "k"), ("ECHO", "hey")):
        c.send(*cmd)
        c.expect_error("ERR Can't execute '%s'" % cmd[0].lower())
    sub(c, y, 2)
    other.check("SET", "k", "v", to=OK)


@stage("lf1")
def _(e):
    e.start()
    c, other = e.client("client 1"), e.client("client 2")
    sub(c, word(), 1)
    c.check("PING", to=["pong", ""])
    other.check("PING", to=PONG)


@stage("hf2")
def _(e):
    e.start()
    x, y = words(2)
    for i, ch in enumerate((x, y, y)):
        sub(e.client("client %d" % (i + 1)), ch, 1)
    p = e.client("publisher")
    p.check("PUBLISH", y, "msg", to=2)
    p.check("PUBLISH", x, "msg", to=1)
    p.check("PUBLISH", "nobody-listens", "msg", to=0)


@stage("dn4")
def _(e):
    e.start()
    x, y = words(2)
    cs = [e.client("client %d" % i) for i in (1, 2, 3)]
    for c, ch in zip(cs, (x, x, y)):
        sub(c, ch, 1)
    p = e.client("publisher")
    p.check("PUBLISH", x, "hello", to=2)
    for c in cs[:2]:
        c.expect(["message", x, "hello"])
    cs[2].expect_silence(0.1, "A client got a message from a channel it is not subscribed to.")
    p.check("PUBLISH", y, "world", to=1)
    cs[2].expect(["message", y, "world"])


@stage("ze9")
def _(e):
    e.start()
    x, y, z = words(3)
    one, two, p = e.client("client 1"), e.client("client 2"), e.client("publisher")
    sub(one, x, 1)
    sub(one, z, 2)
    sub(two, x, 1)
    sub(two, y, 2)
    p.check("PUBLISH", x, "before", to=2)
    one.expect(["message", x, "before"])
    two.expect(["message", x, "before"])
    one.check("UNSUBSCRIBE", x, to=["unsubscribe", x, 1])
    one.check("UNSUBSCRIBE", "never-subscribed", to=["unsubscribe", "never-subscribed", 1])
    p.check("PUBLISH", x, "after", to=1)
    two.expect(["message", x, "after"])
    one.expect_silence(0.1, "A client got a message after it unsubscribed.")
    p.check("PUBLISH", z, "still here", to=1)
    one.expect(["message", z, "still here"])


# ==================== Sorted sets ====================
def zadd(c, k, *pairs):
    for score, m in pairs:
        c.check("ZADD", k, score, m, to=1)


@stage("ct1")
def _(e):
    e.start()
    e.client().check("ZADD", word(), round(random.uniform(1, 99), 1), word(), to=1)


@stage("hf1")
def _(e):
    e.start()
    c, k, m = e.client(), word(), words(3)
    zadd(c, k, (20.0, m[0]), (30.1, m[1]), (40.2, m[2]))
    c.check("ZADD", k, 100.0, m[0], to=0)
    c.check("ZADD", k, 1, "extra-1", 2, "extra-2", to=2)


FIVE = ((100.0, "foo"), (100.0, "bar"), (20.0, "baz"), (30.1, "caz"), (40.2, "paz"))
ORDER = ["baz", "caz", "paz", "bar", "foo"]


@stage("lg6")
def _(e):
    e.start()
    c, k = e.client(), word()
    zadd(c, k, *FIVE)
    for m in ("caz", "baz", "foo", "bar"):
        c.check("ZRANK", k, m, to=ORDER.index(m))
    c.check("ZRANK", k, "missing-member", to=NIL)
    c.check("ZRANK", "missing-key", "foo", to=NIL)


@stage("ic1")
def _(e):
    e.start()
    c, k = e.client(), word()
    zadd(c, k, *FIVE)
    c.check("ZRANGE", k, 2, 4, to=ORDER[2:])
    c.check("ZRANGE", k, 0, 1, to=ORDER[:2])
    c.check("ZRANGE", k, 1, 50, to=ORDER[1:])
    c.check("ZRANGE", k, 5, 9, to=[])
    c.check("ZRANGE", k, 3, 1, to=[])
    c.check("ZRANGE", "missing-key", 0, 1, to=[])


@stage("bj4")
def _(e):
    e.start()
    c, k = e.client(), word()
    zadd(c, k, *FIVE)
    c.check("ZRANGE", k, 2, -1, to=ORDER[2:])
    c.check("ZRANGE", k, -2, -1, to=ORDER[-2:])
    c.check("ZRANGE", k, 0, -3, to=ORDER[:3])
    c.check("ZRANGE", k, -50, 1, to=ORDER[:2])


@stage("kn4")
def _(e):
    e.start()
    c, k = e.client(), word()
    zadd(c, k, *FIVE)
    c.check("ZCARD", k, to=5)
    c.check("ZADD", k, 1.5, "foo", to=0)
    c.check("ZCARD", k, to=5)
    c.check("ZCARD", "missing-key", to=0)


@stage("gd7")
def _(e):
    e.start()
    c, k = e.client(), word()
    zadd(c, k, *FIVE)
    c.check("ZSCORE", k, "caz", to="30.1")
    c.check("ZSCORE", k, "baz", to="20")
    c.check("ZADD", k, 100.99, "caz", to=0)
    c.check("ZSCORE", k, "caz", to="100.99")
    c.check("ZSCORE", k, "missing-member", to=NIL)
    c.check("ZSCORE", "missing-key", "foo", to=NIL)


@stage("sq7")
def _(e):
    e.start()
    c, k = e.client(), word()
    zadd(c, k, *FIVE)
    c.check("ZREM", k, "paz", to=1)
    c.check("ZRANGE", k, 0, -1, to=["baz", "caz", "bar", "foo"])
    c.check("ZREM", k, "paz", to=0)
    c.check("ZREM", "missing-key", "foo", to=0)


# ==================== Bitmaps ====================
def setbits(c, k, *offsets):
    for o in offsets:
        c.check("SETBIT", k, o, 1, to=0)


@stage("bq9")
def _(e):
    e.start()
    c, k, o = e.client(), word(), random.randint(0, 7)
    c.check("SETBIT", k, o, 1, to=0)
    c.check("SETBIT", k, o, 0, to=1)


@stage("qj1")
def _(e):
    e.start()
    c, k = e.client(), word()
    on, off = random.sample(range(8), 2)
    setbits(c, k, on)
    c.check("GETBIT", k, on, to=1)
    c.check("GETBIT", k, off, to=0)
    c.check("GETBIT", k, 5000, to=0)
    c.check("GETBIT", "missing-key", 2, to=0)


@stage("yj2")
def _(e):
    e.start()
    c, k, ch = e.client(), word(), random.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    c.check("SET", k, ch, to=OK)
    for i in range(8):
        c.check("GETBIT", k, i, to=ord(ch) >> (7 - i) & 1)


@stage("pk5")
def _(e):
    e.start()
    c, k = e.client(), word()
    setbits(c, k, 1)
    c.check("GET", k, to="@")
    setbits(c, k, 7)
    c.check("GET", k, to="A")
    setbits(c, k, 0)
    c.check("GET", k, to=b"\xc1")


@stage("yf6")
def _(e):
    e.start()
    c, k = e.client(), word()
    setbits(c, k, 1)
    c.check("STRLEN", k, to=1)
    o = random.randint(9, 15)
    setbits(c, k, o)
    c.check("GETBIT", k, o, to=1)
    c.check("GETBIT", k, 1, to=1)
    c.check("STRLEN", k, to=2)
    setbits(c, k, 39)
    c.check("STRLEN", k, to=5)
    setbits(c, k, 2)
    c.check("STRLEN", k, to=5)
    c.check("GETBIT", k, 39, to=1)
    c.check("STRLEN", "missing-key", to=0)


@stage("nx3")
def _(e):
    e.start()
    c, k = e.client(), word()
    setbits(c, k, 1, 10, 12, 23)
    for args, n in (((), 4), ((0, 0), 1), ((1, 1), 2), ((1, 2), 3), ((0, 50), 4), ((5, 9), 0)):
        c.check("BITCOUNT", k, *args, to=n)
    c.check("BITCOUNT", "missing-key", to=0)


@stage("hv4")
def _(e):
    e.start()
    c, (x, y, d) = e.client(), words(3)
    setbits(c, x, 0, 4)
    setbits(c, y, 0, 6)
    c.check("BITOP", "AND", d, x, y, to=1)
    for o, want in ((0, 1), (4, 0), (6, 0)):
        c.check("GETBIT", d, o, to=want)


@stage("dk2")
def _(e):
    e.start()
    c, (x, y, d) = e.client(), words(3)
    setbits(c, x, 1, 10)
    setbits(c, y, 1)
    c.check("BITOP", "AND", d, x, y, to=2)
    c.check("GETBIT", d, 1, to=1)
    c.check("GETBIT", d, 10, to=0)
    c.check("STRLEN", d, to=2)


@stage("fr8")
def _(e):
    e.start()
    c, (x, y, d, x2, y2, d2) = e.client(), words(6)
    setbits(c, x, 0, 4)
    setbits(c, y, 0, 6)
    c.check("BITOP", "OR", d, x, y, to=1)
    for o, want in ((0, 1), (4, 1), (6, 1), (5, 0)):
        c.check("GETBIT", d, o, to=want)
    setbits(c, x2, 1, 10)
    setbits(c, y2, 1)
    c.check("BITOP", "OR", d2, x2, y2, to=2)
    c.check("GETBIT", d2, 10, to=1)


# ==================== Geospatial ====================
LAT, LON = 85.05112878, 180.0
PLACES = {"Paris": (2.2944692, 48.8584625), "London": (-0.0884948, 51.506479), "Munich": (11.5030378, 48.164271),
          "Palermo": (13.361389, 38.115556), "Catania": (15.087269, 37.502669), "Sydney": (151.2092955, -33.8688197)}


def geo_score(lon, lat):
    y = int((lat + LAT) / (2 * LAT) * (1 << 26))
    x = int((lon + LON) / (2 * LON) * (1 << 26))
    return sum(((y >> i) & 1) << (2 * i) | ((x >> i) & 1) << (2 * i + 1) for i in range(26))


def geo_decode(score):
    y = sum(((score >> (2 * i)) & 1) << i for i in range(26))
    x = sum(((score >> (2 * i + 1)) & 1) << i for i in range(26))
    step = 1 << 26
    return -LON + (x + 0.5) / step * 2 * LON, -LAT + (y + 0.5) / step * 2 * LAT


def geo_dist(a, c):
    (lon1, lat1), (lon2, lat2) = (map(math.radians, geo_decode(geo_score(*p))) for p in (a, c))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6372797.560856 * math.asin(math.sqrt(h))


def geoadd(c, k, names):
    for n in names:
        c.check("GEOADD", k, *PLACES[n], n, to=1)


def number(x, what):
    ensure(type(x) is bytes, "%s should be a bulk string.\n  got  %s" % (what, show(encode(x))))
    try:
        return float(x)
    except ValueError:
        raise Fail("%s should be a number.\n  got  %s" % (what, show(x)))


def positions(c, k, *names):
    got = c.call("GEOPOS", k, *names)
    ensure(isinstance(got, list) and len(got) == len(names), "GEOPOS should reply with one array element per requested member.\n  got  " + show(encode(got)))
    out = []
    for p in got:
        if p is NIL_ARRAY:
            out.append(None)
            continue
        ensure(isinstance(p, list) and len(p) == 2, "A position should be an array of longitude and latitude, or a null array.\n  got  " + show(encode(p)))
        out.append((number(p[0], "Longitude"), number(p[1], "Latitude")))
    return out


@stage("zt4")
def _(e):
    e.start()
    geoadd(e.client(), word(), [random.choice(list(PLACES))])


@stage("ck3")
def _(e):
    e.start()
    c, k = e.client(), word()
    c.check("GEOADD", k, -180, 85.05112878, "edge-1", to=1)
    c.check("GEOADD", k, 180, -85.05112878, "edge-2", to=1)
    for lon, lat, parts in ((200, 10, ["longitude"]), (-180.5, 10, ["longitude"]), (20, 90, ["latitude"]), (20, -85.06, ["latitude"]), (200, 100, ["longitude", "latitude"])):
        c.send("GEOADD", k, lon, lat, "bad")
        c.expect_error("ERR", *parts)


@stage("tn5")
def _(e):
    e.start()
    c, k = e.client(), word()
    geoadd(c, k, ["Paris"])
    c.check("ZRANGE", k, 0, -1, to=["Paris"])


@stage("cr3")
def _(e):
    e.start()
    c, k = e.client(), word()
    geoadd(c, k, PLACES)
    for n, p in PLACES.items():
        got, want = number(c.call("ZSCORE", k, n), "A score"), geo_score(*p)
        ensure(got == want, "Wrong score for %s %s.\n  expected  %d\n  got       %d" % (n, p, want, got))


@stage("xg4")
def _(e):
    e.start()
    c, k = e.client(), word()
    geoadd(c, k, ["London", "Munich"])
    got = positions(c, k, "London", "missing-place", "Munich")
    ensure([p is None for p in got] == [False, True, False], "Only missing members should be null arrays.")
    ensure(positions(c, "missing-key", "London", "Munich") == [None, None], "For a missing key, every position should be a null array.")


@stage("hb5")
def _(e):
    e.start()
    c, k = e.client(), word()
    for n, p in PLACES.items():
        c.check("ZADD", k, geo_score(*p), n, to=1)
    for n, p in PLACES.items():
        (got,), want = positions(c, k, n), geo_decode(geo_score(*p))
        ensure(got and all(abs(g - w) < 1e-6 for g, w in zip(got, want)), "Wrong position for score %d.\n  expected about  %.6f, %.6f\n  got             %s" % (geo_score(*p), *want, got))


@stage("ek6")
def _(e):
    e.start()
    c, k = e.client(), word()
    geoadd(c, k, PLACES)
    for x, y in (("Munich", "Paris"), ("Palermo", "Catania"), ("London", "Sydney")):
        got, want = number(c.call("GEODIST", k, x, y), "The distance"), geo_dist(PLACES[x], PLACES[y])
        ensure(abs(got - want) < 0.05, "Wrong distance from %s to %s in metres.\n  expected  %.4f\n  got       %s" % (x, y, want, got))


@stage("rm9")
def _(e):
    e.start()
    c, k = e.client(), word()
    geoadd(c, k, ["Munich", "Paris", "London"])
    for lon, lat, r, unit, want in ((2, 48, 100000, "m", ["Paris"]), (2, 48, 500, "km", ["London", "Paris"]), (11, 50, 300000, "m", ["Munich"]), (100, 0, 1000, "m", [])):
        got = c.call("GEOSEARCH", k, "FROMLONLAT", lon, lat, "BYRADIUS", r, unit)
        ensure(isinstance(got, list) and sorted(map(bytes, got)) == [w.encode() for w in want], "Wrong places in range (any order is fine).\n  expected  %s\n  got       %s" % (want, show(encode(got))))


# ==================== Authentication ====================
def getuser(c):
    got = c.call("ACL", "GETUSER", "default")
    ensure(isinstance(got, list) and got and len(got) % 2 == 0, "ACL GETUSER should reply with an array of name/value pairs.\n  got  " + show(encode(got)))
    return dict(zip(map(bytes, got[::2]), got[1::2])), got


@stage("jn4")
def _(e):
    e.start()
    e.client().check("ACL", "WHOAMI", to="default")


@stage("gx8")
def _(e):
    e.start()
    f, raw = getuser(e.client())
    ensure(raw[0] == b"flags" and isinstance(raw[1], list), "The reply should start with \"flags\" and an array.\n  got  " + show(encode(raw)))


@stage("ql6")
def _(e):
    e.start()
    f, raw = getuser(e.client())
    ensure(b"nopass" in f.get(b"flags", []), "The flags array should contain nopass.\n  got  " + show(encode(raw)))


@stage("pl7")
def _(e):
    e.start()
    f, raw = getuser(e.client())
    ensure(b"nopass" in f.get(b"flags", []), "The flags array should contain nopass.\n  got  " + show(encode(raw)))
    ensure(f.get(b"passwords") == [], "\"passwords\" should be followed by an empty array.\n  got  " + show(encode(raw)))


@stage("uv9")
def _(e):
    e.start()
    c, pw = e.client(), word()
    ensure(b"nopass" in getuser(c)[0].get(b"flags", []), "nopass should be set before a password exists.")
    c.check("ACL", "SETUSER", "default", ">" + pw, to=OK)
    f, raw = getuser(c)
    ensure(b"nopass" not in f.get(b"flags", [b"nopass"]), "nopass should be gone once a password is set.\n  got  " + show(encode(raw)))
    want = hashlib.sha256(pw.encode()).hexdigest().encode()
    ensure(f.get(b"passwords") == [want], "\"passwords\" should hold the SHA-256 of %s as lowercase hex.\n  expected  %s\n  got       %s" % (pw, want.decode(), show(encode(raw))))


@stage("hz3")
def _(e):
    e.start()
    c, pw = e.client(), word()
    c.check("ACL", "SETUSER", "default", ">" + pw, to=OK)
    c.send("AUTH", "default", "wrong-password")
    ensure(c.expect_error("WRONGPASS").startswith(b"WRONGPASS"), "The error should start with WRONGPASS.")
    c.check("AUTH", "default", pw, to=OK)


@stage("nm2")
def _(e):
    e.start()
    c = e.client("client 1")
    c.check("ACL", "SETUSER", "default", ">" + word(), to=OK)
    c.check("ACL", "WHOAMI", to="default")
    z = e.client("client 2")
    z.send("ACL", "WHOAMI")
    ensure(z.expect_error("NOAUTH").startswith(b"NOAUTH"), "The error should start with NOAUTH.")


@stage("ws7")
def _(e):
    e.start()
    c, pw = e.client("client 1"), word()
    c.check("ACL", "SETUSER", "default", ">" + pw, to=OK)
    c.check("ACL", "WHOAMI", to="default")
    z = e.client("client 2")
    for cmd in (("PING",), ("SET", "k", "v")):
        z.send(*cmd)
        z.expect_error("NOAUTH")
    z.check("AUTH", "default", pw, to=OK)
    z.check("PING", to=PONG)
    z.check("SET", "k", "v", to=OK)
