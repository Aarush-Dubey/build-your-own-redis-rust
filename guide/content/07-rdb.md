# RDB Persistence
An RDB file is a compact snapshot of the whole database. Your server reads one when it starts.

The layout is simple once you see it as a sequence of marked parts:

```text
REDIS0011                header: magic word + version
FA <name> <value>        metadata, any number of times
FE <number>              a database begins
FB <keys> <expiries>     how many entries follow
[FC <8 bytes>]           optional expiry in ms, little-endian
[FD <4 bytes>]           optional expiry in s, little-endian
00 <key> <value>         one string entry
FF <8 bytes>             the end, with a checksum
```

## zg5 | RDB file config | Easy
Two flags say where the file is: `--dir` and `--dbfilename`. Clients can read settings with `CONFIG GET`, which returns the name and the value.

```wire
> CONFIG GET dir
< ["dir","/tmp/redis-files"]
> CONFIG GET dbfilename
< ["dbfilename","dump.rdb"]
```

### What the test checks
- Both settings return what was passed on the command line.

### Hints
- Keep settings in a map from name to value, and `CONFIG GET` is a single lookup. AOF adds more settings later.

## jz6 | Read a key | Hard
Load the file at startup, and list its keys with `KEYS *`.

```wire
> KEYS *
< ["foo"]
```

**Lengths** come before every string. The top two bits of the first byte tell you how to read them:

| Top bits | Meaning |
|---|---|
| `00` | The other 6 bits are the length |
| `01` | The other 6 bits and the next byte, 14 bits together |
| `10` | The next 4 bytes, big-endian |
| `11` | Not a length: a number stored as 1, 2 or 4 bytes (`C0`, `C1`, `C2`), little-endian |

### What the test checks
- For a file with one key, `KEYS *` returns an array with that key.

### Hints
- Read the whole file with `fs::read`, then move through it with a small `Reader { data, pos }`. Give it methods like `byte()`, `take(n)`, `length()` and `string()`.
- Metadata has to be read to be skipped. Real files contain a number there (`C0`), so handle the `11` case too.
- If the file doesn't exist, start with an empty database. That isn't an error.
- To look inside a file: `xxd dump.rdb`

## gc6 | Read a string value | Medium
Store the values as well, so that `GET` works.

```wire
> GET foo
< "bar"
```

### What the test checks
- `GET` returns the value of the key in the file.

### Hints
- Insert into the same map that `SET` uses, and `GET` needs no change.

## jw4 | Read multiple keys | Medium
Keep reading entries until you reach `FF`.

```wire
> KEYS *
< ["foo","bar","baz"]
```

### What the test checks
- Three to five keys, in any order.

### Hints
- A `loop` with a `match` on the marker byte handles every part of the file, in any order.

## dq3 | Read multiple string values | Easy
All values should be readable, including long ones.

```wire
> GET foo
< "123"
> GET bar
< "456"
```

### What the test checks
- Four keys with short values, and one value of **200 bytes**. Its length doesn't fit in 6 bits, so it uses the 14-bit form.

### Hints
- For the 14-bit form: `((first & 0x3f) as usize) << 8 | second as usize`

## sm4 | Read value with expiry | Medium
An entry may have an expiry in front of it: `FC` with milliseconds or `FD` with seconds. Both are Unix times.

```wire
> GET still-valid
< "bar"
> GET long-gone
< nil
```

### What the test checks
- One key without an expiry, one that expired years ago, one that expires in an hour (`FC`), and another (`FD`).

### Hints
- `u64::from_le_bytes(...)` and `u32::from_le_bytes(...)`. These are little-endian, while lengths are big-endian.
- Convert seconds to milliseconds so that you store only one kind.
- Remember the expiry, use it for the next entry, and then reset it. `expiry.take()` does both.
