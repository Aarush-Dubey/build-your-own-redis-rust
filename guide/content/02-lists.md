# Lists
Ordered sequences you can push to and pop from at both ends. The last two stages introduce **blocking**: a client that waits until another client adds something.

Your values can now be more than strings. Before you start, turn the stored value into an enum such as `enum Value { Str(Vec<u8>), List(VecDeque<Vec<u8>>) }`.

## mh6 | Create a list | Easy
`RPUSH` adds an element to the right end of a list. If the key does not exist, it creates the list first. The reply is the list's new length.

```wire
> RPUSH fruits apple
< :1
```

Now that there are two kinds of value, a command can meet the wrong one:

```wire
> SET name redis
< +OK
> RPUSH name apple
< -WRONGTYPE Operation against a key holding the wrong kind of value
```

### What the test checks
- `RPUSH` on a new key returns `:1\r\n`.

### Hints
- `VecDeque` is a good fit, because both ends are fast.
- `db.entry(key).or_insert_with(...)` covers "create it if missing".
- Write one helper that returns the list, nothing, or the `WRONGTYPE` error. Every list command can start with it.

## tn7 | Append an element | Easy
Pushing to a list that already exists adds to its end.

```wire
> RPUSH fruits apple
< :1
> RPUSH fruits banana
< :2
```

### What the test checks
- Three pushes to the same key return 1, 2 and 3.

### Hints
- If you used `entry()` in the last stage, this may already work. Run the test and see.

## lx4 | Append multiple elements | Easy
One `RPUSH` can carry several elements. They are added from left to right, and there is one reply with the final length.

```wire
> RPUSH fruits apple banana cherry
< :3
> RPUSH fruits kiwi plum
< :5
```

### What the test checks
- Pushing three elements returns 3, and then two more returns 5.

### Hints
- Everything after the key is an element, so loop over `args[2..]`.

## sf6 | List elements (positive indexes) | Medium
`LRANGE key start stop` returns part of a list. Indexes start at 0, and `stop` is **included**.

```wire
> RPUSH letters a b c d e
< :5
> LRANGE letters 0 2
< ["a","b","c"]
> LRANGE letters 3 1
< []
```

Nothing here is an error:

- `stop` past the end: stop at the last element.
- `start` past the end, `start` greater than `stop`, or a missing key: reply with an empty array, `*0\r\n`.

### What the test checks
- Several normal ranges, a range that runs past the end, and each of the empty cases above.

### Hints
- Write a helper that takes the length, `start` and `stop` and returns a clean range. `ZRANGE` and `BITCOUNT` can use it later.

## ri1 | List elements (negative indexes) | Easy
Negative indexes count from the end: `-1` is the last element, `-2` the one before it.

```wire
> RPUSH letters a b c d e
< :5
> LRANGE letters 2 -1
< ["c","d","e"]
> LRANGE letters -2 -1
< ["d","e"]
```

A negative `start` that goes past the beginning counts as 0.

### What the test checks
- Ranges with a negative `start`, a negative `stop`, or both.
- `LRANGE key -50 1` begins at the first element.

### Hints
- Calculate in `i64` and convert to `usize` at the very end. `-1 as usize` is an enormous number, and slicing with it panics.

## gu5 | Prepend elements | Easy
`LPUSH` adds to the **left** end. Several elements go in one at a time, so they end up in reverse order.

```wire
> LPUSH letters c
< :1
> LPUSH letters b a
< :3
> LRANGE letters 0 -1
< ["a","b","c"]
```

### What the test checks
- `LPUSH` returns the new length.
- `LRANGE` shows the elements in the right order.

### Hints
- Call `push_front` once per element, in the order they arrive. The reversal happens by itself.

## fv6 | Query list length | Easy
`LLEN` returns how many elements a list has. A missing key counts as an empty list.

```wire
> LLEN letters
< :5
> LLEN missing
< :0
```

### What the test checks
- The length of a list with a random number of elements.
- `:0\r\n` for a missing key.

### Hints
- `list.len()` is an integer reply: `:5\r\n`. For a missing key, reply `:0\r\n` without creating the list.

## ef1 | Remove an element | Easy
`LPOP` removes the first element and returns it. If there is nothing to remove, it returns a null bulk string.

```wire
> RPUSH letters a b c d
< :4
> LPOP letters
< "a"
> LRANGE letters 0 -1
< ["b","c","d"]
```

### What the test checks
- `LPOP` returns the first element and the rest stay in order.
- `LPOP` on a missing key returns `$-1\r\n`.

### Hints
- Redis never keeps empty lists. When you remove the last element, remove the key too.

## jp1 | Remove multiple elements | Easy
With a count, `LPOP` removes that many elements and replies with an **array**.

```wire
> RPUSH letters a b c d
< :4
> LPOP letters 2
< ["a","b"]
> LRANGE letters 0 -1
< ["c","d"]
```

### What the test checks
- The removed elements come back as an array, in order.
- A count larger than the list removes everything that is left.

### Hints
- `list.drain(..n.min(list.len()))` removes and returns in one step.

## ec3 | Blocking retrieval | Hard
`BLPOP` is an `LPOP` that is willing to wait. If the list is empty, the client hears nothing until another client pushes. The last argument is a timeout in seconds, and `0` means wait forever.

```wire
A> BLPOP jobs 0
# A is waiting
B> RPUSH jobs build
B< :1
A< ["jobs","build"]
```

If several clients wait on the same key, the one that has waited **longest** is served first.

### What the test checks
- `BLPOP` stays silent while the list is empty, and replies as soon as an element arrives.
- With two clients waiting, one push wakes only the first. The next push goes to the second.
- The element is gone from the list afterwards.

### Hints
- Other clients must keep working while this one waits, so you can't hold the lock. A `Condvar` is made for this: `wait` releases the lock while it sleeps and takes it back when it wakes.
- Keep a queue of waiting clients for each key. A client may take an element only when it is at the front of the queue.
- After each push, call `notify_all()`. Everyone wakes up, checks, and goes back to sleep if it isn't their turn.
- Always wait in a loop that checks the condition again. Condvars can wake up for no reason.

```rust
let mut st = state.lock().unwrap();
while !ready(&st) {
    st = changed.wait(st).unwrap(); // unlocked while asleep
}
```

## xj7 | Blocking retrieval with timeout | Medium
Now respect the timeout. It is in seconds and may be a fraction, such as `0.5`. If nothing arrives in time, reply with a **null array**.

```wire
> BLPOP jobs 0.3
# 0.3 seconds later
< nil-array
```

### What the test checks
- With `BLPOP key 0.3`, nothing arrives early, and then `*-1\r\n`.
- If an element arrives before the timeout, the client gets it straight away.

### Hints
- Use `Condvar::wait_timeout`. Work out a fixed deadline once. Starting a full timeout again after every wake-up would make it wait too long.
- Take the client out of the waiting queue when it gives up, or it will block the ones behind it.
- This is a null *array* (`*-1`), not a null bulk string (`$-1`).
