# Optimistic Locking
`WATCH` protects a transaction from changes made by others. You watch a key, and if anyone touches it before your `EXEC`, the transaction is cancelled and you try again. **Do Transactions first.**

One simple design: keep a version number per key and raise it on every write. `WATCH` remembers the versions, and `EXEC` compares them.

## jb7 | The WATCH command | Easy
Accept `WATCH key` and reply `OK`.

```wire
> WATCH foo
< +OK
```

### What the test checks
- `WATCH` returns `+OK\r\n`.

### Hints
- Reply with the simple string `+OK\r\n`. The next stages make it do something.

## jq9 | WATCH inside transaction | Easy
Watching only makes sense before the transaction starts. After `MULTI`, it is an error.

```wire
> MULTI
< +OK
> WATCH foo
< -ERR WATCH inside MULTI is not allowed
```

### What the test checks
- The error mentions `WATCH`, `inside MULTI` and `not allowed`.

### Hints
- Like `EXEC`, this must be handled before the "queue everything" rule.

## mh8 | Tracking key modifications | Hard
This is the main part. If a watched key was changed, `EXEC` runs nothing and returns a null array.

```wire
A> WATCH foo
A< +OK
A> MULTI
A< +OK
A> SET bar 300
A< +QUEUED
B> SET foo 200
B< +OK
A> EXEC
A< nil-array
```

### What the test checks
- After the watched key is changed, `EXEC` returns `*-1\r\n` and the queued `SET` never happened.
- If another key is changed instead, the transaction runs normally.

### Hints
- Keep `versions: HashMap<Vec<u8>, u64>` in `State`. Each write command adds 1 to the version of its key.
- The client stores `watched: HashMap<Vec<u8>, u64>`.
- Compare and run under the same lock. Otherwise someone can change the key in between.
- Look for one place that every write goes through, and raise the version there. AOF and replication will use the same place.

## fp0 | Watching multiple keys | Easy
`WATCH` takes any number of keys. One changed key is enough to cancel.

```wire
A> WATCH foo bar
A< +OK
A> MULTI
A< +OK
A> SET bar 300
A< +QUEUED
B> SET foo 200
B< +OK
A> EXEC
A< nil-array
```

### What the test checks
- The transaction is cancelled when the first of two watched keys changes, and also when the second does.

### Hints
- Loop over `cmd[1..]` and remember one version for each key. At `EXEC`, use `any(...)` to find a changed one.

## uo9 | Watching missing keys | Medium
You can watch a key that doesn't exist yet. Creating it counts as a change.

```wire
A> WATCH foo
A< +OK
B> SET foo 200
B< +OK
A> MULTI
A< +OK
A> SET foo 300
A< +QUEUED
A> EXEC
A< nil-array
```

### What the test checks
- `EXEC` is cancelled, and `foo` keeps the other client's value.

### Hints
- Treat a key without a version as version 0.

## bn1 | The UNWATCH command | Easy
`UNWATCH` forgets everything this client was watching.

```wire
A> WATCH foo
A< +OK
B> SET foo 200
B< +OK
A> UNWATCH
A< +OK
A> MULTI
A< +OK
A> SET foo 400
A< +QUEUED
A> EXEC
A< ["+OK"]
```

### What the test checks
- `UNWATCH` returns `+OK\r\n`.
- The transaction runs, although a key had changed.

### Hints
- Clear the client's list of watched keys: `self.watched.clear()`.

## fn4 | Unwatch on EXEC | Easy
`EXEC` always clears the watch list, whether the transaction ran or was cancelled. The next one starts fresh.

```wire
A> EXEC
A< nil-array
A> MULTI
A< +OK
A> SET bar 300
A< +QUEUED
A> EXEC
A< ["+OK"]
```

### What the test checks
- The first transaction is cancelled. The second one, without a new `WATCH`, runs.

### Hints
- `std::mem::take(&mut self.watched)` reads the list and clears it at once, so no path can forget.

## hq1 | Unwatch on DISCARD | Easy
`DISCARD` clears the watch list as well.

```wire
A> WATCH foo
A< +OK
A> MULTI
A< +OK
B> SET foo 400
B< +OK
A> DISCARD
A< +OK
A> MULTI
A< +OK
A> SET bar 300
A< +QUEUED
A> EXEC
A< ["+OK"]
```

### What the test checks
- After `DISCARD`, a new transaction runs even though `foo` had changed.

### Hints
- Clear the watch list in the same place where you drop the queue.
