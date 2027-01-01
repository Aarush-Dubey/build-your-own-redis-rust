# Transactions
Group several commands so that they run one after another with nothing in between. You start with `INCR`, which is useful to have inside a transaction, then build `MULTI`, `EXEC` and `DISCARD`.

Each connection needs some state of its own from here on. Make a `Client` struct that lives in the connection's thread.

## si4 | The INCR command (1/3) | Easy
`INCR` adds 1 to a number and returns the result as an integer. Numbers are stored as ordinary strings.

```wire
> SET visits 41
< +OK
> INCR visits
< :42
> GET visits
< "42"
```

### What the test checks
- Two `INCR`s on a random number, and then `GET` returns the result as a bulk string.

### Hints
- Change only the value. An expiry on the key stays as it is.
- Parse the bytes to `i64`, add one, and store them as text again. Do it all under one lock so that no other client can slip in between.

## lz8 | The INCR command (2/3) | Very easy
A missing key counts as 0, so the first `INCR` gives 1.

```wire
> INCR new-counter
< :1
```

### What the test checks
- `INCR` on a missing key returns 1, and again returns 2.

### Hints
- Start from 0 when the lookup finds nothing, and store the result like any other string.

## mk1 | The INCR command (3/3) | Easy
If the value isn't a number, reply with an error and leave the value alone.

```wire
> SET name redis
< +OK
> INCR name
< -ERR value is not an integer or out of range
```

### What the test checks
- The exact error message.
- The old value is still there.

### Hints
- `checked_add(1)` returns `None` on overflow. A plain `+ 1` panics in a debug build and wraps around in a release build.
- Have your command functions return an error `Reply`. Never `unwrap()` something a client sent: a panic would end that client's connection, and could poison the lock for everyone.

## pn0 | The MULTI command | Very easy
`MULTI` starts a transaction. For now, just reply `OK`.

```wire
> MULTI
< +OK
```

### What the test checks
- `MULTI` returns `+OK\r\n`.

### Hints
- Reply with the simple string `+OK\r\n`. Remembering that a transaction is open comes in the next stages.

## lo4 | The EXEC command | Easy
`EXEC` runs a transaction. If none was started, that is an error.

```wire
> EXEC
< -ERR EXEC without MULTI
```

### What the test checks
- The exact error when there was no `MULTI`.

### Hints
- A good way to store this per client is `queue: Option<Vec<Command>>`. `None` means no transaction is open.

## we1 | Empty transaction | Easy
A transaction with nothing in it returns an empty array. Afterwards it is over.

```wire
> MULTI
< +OK
> EXEC
< []
> EXEC
< -ERR EXEC without MULTI
```

### What the test checks
- `*0\r\n` from the first `EXEC` and the error from the second.

### Hints
- `MULTI` inside a transaction is an error too. Check `self.queue.is_some()` first.
- `self.queue.take()` returns the queue and leaves `None` behind, in one step.

## rs9 | Queueing commands | Medium
After `MULTI`, commands are not run. They are remembered, and each one is answered with `QUEUED`.

```wire
A> MULTI
A< +OK
A> SET foo 41
A< +QUEUED
B> GET foo
B< nil
```

### What the test checks
- Both commands return `+QUEUED\r\n`.
- Another client can't see any change.

### Hints
- `EXEC` and `DISCARD` must not be queued. Check for them first.
- The transaction belongs to one connection. Other clients carry on as normal.

## fy6 | Executing a transaction | Hard
`EXEC` runs the queued commands in order and returns all their replies in one array.

```wire
> MULTI
< +OK
> SET foo 6
< +QUEUED
> INCR foo
< +QUEUED
> EXEC
< ["+OK",7]
> GET foo
< "7"
```

### What the test checks
- Four different commands, and each reply in the array has the right type.
- Another client sees the result.

### Hints
- Take the lock once and hold it for the whole `EXEC`. That is what makes the transaction atomic.
- For this, your command function has to take `&mut State` and **return** a `Reply`. It must not lock or write to the socket itself. If yours does, change that now. AOF, replication and blocking commands all get easier.

```rust
fn run(st: &mut State, cmd: &[Vec<u8>]) -> Reply
```

## rl9 | The DISCARD command | Easy
`DISCARD` throws the queue away. Without an open transaction, it is an error.

```wire
> MULTI
< +OK
> SET foo 41
< +QUEUED
> DISCARD
< +OK
> DISCARD
< -ERR DISCARD without MULTI
```

### What the test checks
- After `DISCARD`, the key still has its old value.
- The second `DISCARD` returns the exact error.

### Hints
- `if self.queue.take().is_some()` tells you whether a transaction was open, and closes it at the same time.
- Nothing has to be undone, because queued commands never ran.

## sg9 | Failures within transactions | Medium
If a command fails while `EXEC` runs, the others still run. The error simply takes its place in the array. Redis has no rollback.

```wire
> SET foo abc
< +OK
> SET bar 41
< +OK
> MULTI
< +OK
> INCR foo
< +QUEUED
> INCR bar
< +QUEUED
> EXEC
< ["-ERR value is not an integer or out of range",42]
```

### What the test checks
- The array holds the error first and then `42`.
- Afterwards, `foo` is unchanged and `bar` is 42.

### Hints
- If errors are an ordinary `Reply`, this works without any extra code.

## jf8 | Multiple transactions | Medium
Several clients can have transactions open at once. Each has its own queue.

```wire
A> MULTI
A< +OK
B> MULTI
B< +OK
A> INCR foo
A< +QUEUED
B> INCR foo
B< +QUEUED
A> EXEC
A< [1]
B> EXEC
B< [2]
```

### What the test checks
- Three clients queue the same commands and then run `EXEC` one after another. Each result continues from the one before.

### Hints
- If this fails, your queue is probably in the shared state and not in the `Client`.
