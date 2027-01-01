"""RESP encoding/decoding, a small test client, and a runner for your server."""
import os, random, select, shutil, signal, socket, struct, subprocess, sys, tempfile, time

HOST = "127.0.0.1"


class Fail(Exception):
    """A check did not hold. Everything in here is shown to the user.

    want, got: RESP values or text. sent: the command it was about. fix: how to repair it."""

    def __init__(self, text, want=None, got=None, sent="", fix=""):
        super().__init__(text)
        self.want, self.got, self.sent, self.fix = want, got, sent, fix


class Busy(Exception):
    """Another program uses the port. That says nothing about the user's code."""


# ---------- RESP values ----------
# bytes = bulk string, int = integer, list = array
class Simple(bytes):
    pass


class Error(bytes):
    pass


class _Null:
    def __init__(self, raw, name):
        self.raw, self.name = raw, name

    def __repr__(self):
        return self.name


NIL = _Null(b"$-1\r\n", "null bulk string")
NIL_ARRAY = _Null(b"*-1\r\n", "null array")
OK, PONG, QUEUED = Simple(b"OK"), Simple(b"PONG"), Simple(b"QUEUED")


def b(x):
    return x if isinstance(x, bytes) else str(x).encode()


def val(x):
    """Plain Python value -> RESP value (str becomes a bulk string)."""
    if isinstance(x, str):
        return x.encode()
    if isinstance(x, (list, tuple)):
        return [val(i) for i in x]
    return x


def encode(x):
    if isinstance(x, _Null):
        return x.raw
    if isinstance(x, Simple):
        return b"+" + bytes(x) + b"\r\n"
    if isinstance(x, Error):
        return b"-" + bytes(x) + b"\r\n"
    if isinstance(x, int):
        return b":%d\r\n" % x
    if isinstance(x, list):
        return b"*%d\r\n" % len(x) + b"".join(encode(i) for i in x)
    return b"$%d\r\n" % len(x) + bytes(x) + b"\r\n"


def command(*args):
    return encode([b(a) for a in args])


def same(a, c):
    if isinstance(a, _Null) or isinstance(c, _Null):
        return a is c
    if isinstance(a, list) and isinstance(c, list):
        return len(a) == len(c) and all(same(i, j) for i, j in zip(a, c))
    return type(a) is type(c) and a == c


def show(raw, limit=400):
    """Bytes as you would write them in a Rust byte string."""
    if isinstance(raw, (list, int, _Null)) or type(raw) in (Simple, Error):
        raw = encode(raw)
    out = "".join(
        {13: "\\r", 10: "\\n", 92: "\\\\", 34: '\\"'}.get(c, chr(c) if 32 <= c < 127 else "\\x%02x" % c)
        for c in raw[:limit]
    )
    return '"' + out + '"' + (" ... (%d bytes)" % len(raw) if len(raw) > limit else "")


def words_of(args):
    """A command as you would type it. Long and binary arguments are shortened."""
    out = []
    for a in map(b, args[:12]):
        if len(a) > 80:
            out.append("<%s bytes>" % format(len(a), ","))
        elif a.isascii() and a.decode().isprintable():
            out.append(a.decode() if a and b" " not in a else '"%s"' % a.decode())
        else:
            out.append(show(a))
    return " ".join(out) + (" ... (%d arguments)" % len(args) if len(args) > 12 else "")


def human(x, indent=""):
    """A reply the way redis-cli prints it."""
    if x is NIL or x is NIL_ARRAY:
        return "(nil)"
    if isinstance(x, Error):
        return "(error) " + x.decode(errors="replace")
    if isinstance(x, Simple):
        return x.decode(errors="replace")
    if isinstance(x, int):
        return "(integer) %d" % x
    if isinstance(x, list):
        if not x:
            return "(empty array)"
        return "\n".join((indent if i else "") + "%d) " % (i + 1) + human(v, indent + "   ") for i, v in enumerate(x))
    return show(x, 9999)


class Incomplete(Exception):
    pass


def decode(buf, pos=0):
    """Return (value, next position). Raises Incomplete or Fail."""
    end = buf.find(b"\r\n", pos)
    if pos >= len(buf):
        raise Incomplete
    kind = buf[pos:pos + 1]
    if kind not in b"+-:$*":
        raise Fail("The reply does not start with a RESP type marker (+ - : $ *).\n  got  " + show(buf[pos:]))
    if end < 0:
        raise Incomplete
    line, pos = buf[pos + 1:end], end + 2
    if kind == b"+":
        return Simple(line), pos
    if kind == b"-":
        return Error(line), pos
    try:
        n = int(line)
    except ValueError:
        raise Fail("Expected a number after %r.\n  got  %s" % (kind.decode(), show(buf)))
    if kind == b":":
        return n, pos
    if n == -1:
        return (NIL if kind == b"$" else NIL_ARRAY), pos
    if kind == b"$":
        if len(buf) < pos + n + 2:
            raise Incomplete
        if buf[pos + n:pos + n + 2] != b"\r\n":
            raise Fail("A bulk string's length does not match its content.\n  got  " + show(buf))
        return buf[pos:pos + n], pos + n + 2
    items = []
    for _ in range(n):
        item, pos = decode(buf, pos)
        items.append(item)
    return items, pos


def decode_all(buf):
    out, pos = [], 0
    while pos < len(buf):
        item, pos = decode(buf, pos)
        out.append(item)
    return out


# ---------- connections ----------
class Conn:
    """One socket. Everything sent and received is added to the stage's transcript."""

    def __init__(self, sock, log, name="client"):
        self.sock, self.log, self.name, self.buf = sock, log, name, b""
        self.consumed, self.last = 0, ""  # `last` is the command sent last
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass  # the server has hung up already, which the next read reports

    def raw_send(self, data, label=None):
        self.last = label or show(data)
        self.log.append("%s  sends  %s" % (self.name, self.last))
        try:
            self.sock.sendall(data)
        except OSError:
            raise Fail("Your server closed the connection while the tester was sending.")

    def send(self, *args):
        self.raw_send(command(*args), words_of(args))

    def send_slowly(self, data, size):
        """Send a few bytes at a time, as a slow network would."""
        self.log.append("%s  sends  %s  in pieces of %d bytes" % (self.name, show(data), size))
        self.last = show(data)
        for i in range(0, len(data), size):
            try:
                self.sock.sendall(data[i:i + size])
            except OSError:
                raise Fail("Your server closed the connection after receiving only part of a command.")
            time.sleep(0.002)

    def read_many(self, n, timeout=10.0):
        """Read n replies without writing each one to the transcript."""
        out, pos, deadline = [], 0, time.time() + timeout
        while len(out) < n:
            try:
                value, pos = decode(self.buf, pos)
                out.append(value)
            except Incomplete:
                self.buf, pos = self.buf[pos:], 0
                self._fill(deadline, "reply %d of %d" % (len(out) + 1, n))
        self.buf = self.buf[pos:]
        return out

    def pipeline(self, cmds, want=None, chunk=250, timeout=10.0):
        """Send many commands, `chunk` at a time, and return the replies. With `want`, each reply must equal it."""
        out, want = [], val(want)
        self.log.append("%s  sends  %s%s" % (self.name, words_of(cmds[0]), "  and %s more commands" % format(len(cmds) - 1, ",") if len(cmds) > 1 else ""))
        self.last = words_of(cmds[0])
        for i in range(0, len(cmds), chunk):
            part = cmds[i:i + chunk]
            try:
                self.sock.sendall(b"".join(command(*c) for c in part))
            except OSError:
                raise Fail("Your server closed the connection while the tester was sending.")
            for cmd, got in zip(part, self.read_many(len(part), timeout)):
                if want is not None and not same(got, want):
                    raise Fail("Wrong reply to %s.\n  expected  %s\n  got       %s" % (words_of(cmd), show(encode(want)), show(encode(got))), want, got, words_of(cmd))
                if want is None and isinstance(got, Error):
                    raise Fail("Unexpected error in reply to %s.\n  got  %s" % (words_of(cmd), show(encode(got))), None, got, words_of(cmd))
                out.append(got)
        return out

    def reset(self):
        """Break the connection off without a goodbye."""
        self.log.append("%s  breaks off the connection" % self.name)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        self.close()

    def _fill(self, deadline, what):
        left = deadline - time.time()
        if left <= 0 or not select.select([self.sock], [], [], left)[0]:
            got = "\n  got so far  " + show(self.buf) if self.buf else "\n  got  nothing"
            raise Fail("Timed out waiting for %s.%s" % (what, got), sent=self.last)
        try:
            data = self.sock.recv(65536)
        except OSError:
            data = b""
        if not data:
            raise Fail("Your server closed the connection while the tester waited for %s." % what, sent=self.last)
        self.buf += data

    def read(self, timeout=2.0, what="a reply"):
        deadline = time.time() + timeout
        while True:
            try:
                value, pos = decode(self.buf)
                break
            except Incomplete:
                self._fill(deadline, what)
        raw, self.buf = self.buf[:pos], self.buf[pos:]
        self.consumed += pos
        self.log.append("%s  gets   %s" % (self.name, show(raw)))
        return value

    def read_rdb(self, timeout=2.0):
        """An RDB transfer: $<len>\\r\\n<bytes>, with no trailing \\r\\n."""
        deadline = time.time() + timeout
        while b"\r\n" not in self.buf:
            self._fill(deadline, "the RDB file")
        head, rest = self.buf.split(b"\r\n", 1)
        if not head.startswith(b"$") or not head[1:].isdigit():
            raise Fail("The RDB file must start with $<length>\\r\\n.\n  got  " + show(self.buf))
        n = int(head[1:])
        while len(self.buf) < len(head) + 2 + n:
            self._fill(deadline, "%d bytes of RDB data" % n)
        data = self.buf[len(head) + 2:len(head) + 2 + n]
        self.buf = self.buf[len(head) + 2 + n:]
        self.log.append("%s  gets   RDB file, %d bytes" % (self.name, n))
        return data

    def expect(self, want, timeout=2.0):
        want = val(want)
        try:
            got = self.read(timeout)
        except Fail as e:
            e.want = want
            raise
        if not same(got, want):
            raise Fail("Wrong reply.\n  expected  %s\n  got       %s" % (show(encode(want)), show(encode(got))), want, got, self.last)
        return got

    def call(self, *args, **kw):
        self.send(*args)
        return self.read(**kw)

    def check(self, *args, to, timeout=2.0):
        """Send a command and expect exactly this reply."""
        self.send(*args)
        return self.expect(to, timeout)

    def expect_error(self, *parts, timeout=2.0):
        want = "an error that contains: " + ", ".join(parts)
        try:
            got = self.read(timeout)
        except Fail as e:
            e.want = want
            raise
        if not isinstance(got, Error):
            raise Fail("Expected an error reply (starting with -).\n  got  " + show(encode(got)), want, got, self.last)
        for p in parts:
            if p.lower().encode() not in got.lower():
                raise Fail("The error should contain %r.\n  got  %s" % (p, show(encode(got))), want, got, self.last)
        return got

    def expect_silence(self, seconds, why):
        if self.buf or select.select([self.sock], [], [], seconds)[0]:
            try:
                data = self.buf or self.sock.recv(65536)
            except OSError:
                data = b""
            if not data:
                raise Fail("Your server closed the connection. " + why, "no reply yet, and an open connection", "a closed connection", self.last)
            raise Fail("%s\n  got  %s" % (why, show(data)), "no reply at this point", show(data), self.last)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


# ---------- your server ----------
def port_busy(port):
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex((HOST, port)) == 0


def free_port():
    with socket.socket() as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


class Env:
    """What one stage's check uses: start servers, open clients, make temp folders."""

    def __init__(self, argv):
        self.argv, self.log, self.procs, self.conns, self.cleanup = argv, [], [], [], []
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="stage-"))
        self.port, self.output = 6379, os.path.join(self.tmp, "server-output.txt")
        self.cwd = os.path.join(self.tmp, "cwd")
        os.mkdir(self.cwd)

    def folder(self, name):
        path = os.path.join(self.tmp, name)
        os.makedirs(path, exist_ok=True)
        return path

    def start(self, *args, port=None, wait=True):
        if port:
            args = ("--port", str(port)) + args
        self.port = port or 6379
        deadline = time.time() + 3
        while port_busy(self.port):
            if time.time() > deadline:
                raise Busy("Port %d is in use by another program, so your server can't be tested.\nIs it still running in another terminal, or is another ./stage test running? Stop that and try again." % self.port)
            time.sleep(0.1)
        self.log.append("tester  starts your server" + (" with  " + " ".join('"%s"' % a if " " in a else a for a in args) if args else ""))
        out = open(self.output, "ab")
        proc = subprocess.Popen(self.argv + list(args), stdout=out, stderr=out, stdin=subprocess.DEVNULL,
                                cwd=self.cwd, start_new_session=True)
        out.close()
        self.procs.append(proc)
        if wait:
            self.wait_ready(proc)
        return proc

    def wait_ready(self, proc, timeout=5):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if proc.poll() is not None:
                raise Fail("Your server stopped right after starting (exit code %s)." % proc.returncode)
            if port_busy(self.port):
                return
            time.sleep(0.02)
        raise Fail("Nothing is listening on port %d after %d seconds." % (self.port, timeout))

    def client(self, name="client"):
        try:
            sock = socket.create_connection((HOST, self.port), timeout=2)
        except OSError:
            raise Fail("Could not connect to your server on port %d." % self.port)
        sock.settimeout(None)
        c = Conn(sock, self.log, name)
        self.conns.append(c)
        return c

    def wait(self, seconds):
        self.log.append("tester  waits %g seconds" % seconds)
        time.sleep(seconds)

    def cpu(self):
        """Seconds of processor time your server has used."""
        pid = self.procs[-1].pid
        if sys.platform.startswith("linux"):
            with open("/proc/%d/stat" % pid) as f:
                part = f.read().rsplit(")", 1)[1].split()
            return (int(part[11]) + int(part[12])) / os.sysconf("SC_CLK_TCK")
        out = subprocess.run(["ps", "-o", "cputime=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
        if not out:
            raise Fail("Your server stopped while the tester was measuring it.")
        total = 0.0
        for part in out.replace("-", ":").split(":"):
            total = total * 60 + float(part)
        return total

    def kill(self):
        """Stop every server at once, as a crash or a power cut would."""
        self.log.append("tester  kills your server")
        for p in self.procs:
            if p.poll() is None:
                p.kill()
            p.wait()

    def server_output(self, lines=12):
        try:
            with open(self.output, "rb") as f:
                f.seek(max(0, os.path.getsize(self.output) - 20000))
                text = f.read().decode(errors="replace").strip().splitlines()[-lines:]
        except OSError:
            return []
        return [l if len(l) <= 200 else l[:200] + " ..." for l in text]

    def close(self):
        for fn in self.cleanup:
            fn()
        for c in self.conns:
            c.close()
        for p in self.procs:
            if p.poll() is None:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    p.kill()
            p.wait()
        shutil.rmtree(self.tmp, ignore_errors=True)


WORDS = "apple banana blueberry grape mango orange pear pineapple raspberry strawberry cherry lemon papaya kiwi plum fig".split()


def word():
    return random.choice(WORDS) + "-%d" % random.randint(100, 999)


def words(n):
    return ["%s-%d" % (w, random.randint(100, 999)) for w in random.sample(WORDS, n)]
