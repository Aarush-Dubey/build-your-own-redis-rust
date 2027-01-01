# AOF Persistence
The append-only file takes the opposite approach to a snapshot: every write command is added to a log, and running the log again rebuilds the data. The log is plain RESP, so your parser can already read it.

A small **manifest** file says which log files are in use:

```text
file appendonly.aof.1.incr.aof seq 1 type i
```

## uj3 | Default AOF options | Easy
Add five settings with their defaults to `CONFIG GET`.

| Setting | Default |
|---|---|
| `dir` | the directory the server was started in |
| `appendonly` | `no` |
| `appenddirname` | `appendonlydir` |
| `appendfilename` | `appendonly.aof` |
| `appendfsync` | `everysec` |

```wire
> CONFIG GET appendonly
< ["appendonly","no"]
```

### What the test checks
- Without any flags, all five return their default.

### Hints
- `std::env::current_dir()` gives you the default for `dir`.

## vd9 | AOF options from flags | Easy
Each setting can be changed with a flag of the same name.

```sh
./stage run --dir /tmp/data --appendonly yes --appendfsync always
```

### What the test checks
- All five flags are set and `CONFIG GET` returns the new values.

### Hints
- Fill your settings map with the defaults first, then let the flags overwrite them.

## fm0 | Create append-only directory | Easy
With `--appendonly yes`, create the directory `<dir>/<appenddirname>` when the server starts.

### What the test checks
- The directory exists as soon as the server accepts connections.

### Hints
- `fs::create_dir_all` doesn't mind if it is already there.
- Do all of this before you bind the port.

## dw4 | Create append-only file | Easy
Inside that directory, create an empty file called `<appendfilename>.1.incr.aof`.

```text
<dir>/
  <appenddirname>/
    <appendfilename>.1.incr.aof
```

### What the test checks
- The file exists and is empty.

### Hints
- Only create it if this is the first start. Never empty a file that has data in it.

## pb9 | Create manifest file | Easy
Next to it, create `<appendfilename>.manifest` with one line that names the log:

```text
file <appendfilename>.1.incr.aof seq 1 type i
```

`type i` stands for *incremental*, the kind of log you are writing.

### What the test checks
- The manifest contains exactly this line.

### Hints
- Write the line with `format!("file {name}.1.incr.aof seq 1 type i\n")`, and only if the manifest doesn't exist yet.

## dc8 | Write a single command | Medium
Write each `SET` to the log, in the same RESP form that the client sent.

This time the files already exist, and the manifest names a log with an **unexpected file name**. Read the manifest and use the file it names.

```wire
> SET foo bar
< +OK
# the log now contains *3\r\n$3\r\nSET\r\n$3\r\nfoo\r\n$3\r\nbar\r\n
```

### What the test checks
- After the reply arrives, the command is already in the file named by the manifest.

### Hints
- `OpenOptions::new().append(true)`
- With `--appendfsync always`, call `sync_data()` **before** you reply. The client may then rely on the write being safe.
- In the manifest, look for the line with `type i`. The second word is the file name.

## fi1 | Write multiple commands | Easy
Each write goes to the end of the log, in order.

### What the test checks
- Three `SET`s. After each one, the file holds all commands so far, and nothing else.

### Hints
- Open the file once and keep it in `State`.
- `sync_data()` is slow, because it waits for the disk. Call it after every write only with `always`. With `everysec`, write to the file each time and let one background thread sync it once a second.

## ep6 | Filter write commands | Medium
Only commands that change data belong in the log. `PING`, `GET`, `ECHO` and `CONFIG GET` don't.

### What the test checks
- Reads and writes are mixed, and the file contains only the two `SET`s.

### Hints
- Write one function `is_write(name) -> bool`. Propagation to replicas and `WATCH` need the same answer.
- List every write command you support: `SET`, `RPUSH`, `LPUSH`, `LPOP`, `XADD`, `INCR`, `ZADD`, and so on.

## xz2 | Replay a single command | Medium
When the server starts and a log exists, run every command in it. Afterwards the data is back.

```wire
# the log contains SET foo bar, and the server has just started
> GET foo
< "bar"
```

### What the test checks
- `GET` returns the value from the log, whose name is given by the manifest.
- The log itself has not changed.

### Hints
- Point your command reader at the file instead of a socket. If it accepts any `impl BufRead`, this needs no new parser.
- Don't log commands while you replay them, or the file doubles at every start. Replay first, then open the log for writing.

## kn2 | Replay multiple commands | Easy
Logs usually hold many commands. Run them all, in order.

### What the test checks
- Four keys come back, and for a key that was set twice the later value wins.

### Hints
- Reaching the end of the file between two commands is the normal way to finish.
