# Streams
An append-only log. Each entry has an ID such as `1526919030474-0` and a list of field/value pairs. IDs always increase, which is what makes range queries and "give me everything new" possible.

Model an ID as a pair of numbers, `(u64, u64)`. Rust compares tuples left to right, which is exactly the order you need.

## cc3 | The TYPE command | Easy
`TYPE` says what kind of value a key holds. The reply is a simple string.

```wire
> SET foo bar
< +OK
> TYPE foo
< +string
> TYPE missing
< +none
```

### What the test checks
- `+string\r\n` for a string and `+none\r\n` for a missing key.

### Hints
- If your values are an enum, this is one `match`. If you have done lists, return `list` for those.

## cf6 | Create a stream | Medium
`XADD key id field value [field value ...]` adds an entry to a stream and creates the stream if needed. It returns the entry's ID as a bulk string.

```wire
> XADD weather 0-1 temp 21 humidity 40
< "0-1"
> TYPE weather
< +stream
```

### What the test checks
- `XADD` returns the ID it was given.
- `TYPE` on that key returns `+stream\r\n`.

### Hints
- Keep fields as a `Vec`, not a `HashMap`. Their order matters, and a field may appear twice.

## hq8 | Validating entry IDs | Medium
An ID is `<milliseconds>-<sequence>`. Every new ID must be greater than the last one in the stream: compare the milliseconds first, then the sequence.

```wire
> XADD s 1-1 a 1
< "1-1"
> XADD s 1-1 b 2
< -ERR The ID specified in XADD is equal or smaller than the target stream top item
> XADD s 0-0 b 2
< -ERR The ID specified in XADD must be greater than 0-0
```

`0-0` is never allowed and has its own message, even when the stream is empty.

### What the test checks
- Equal and smaller IDs are refused with the first message, word for word.
- `0-0` is refused with the second message.
- A valid ID still works after a refused one.

### Hints
- Check for `0-0` first. It is also smaller than the last entry, so the order of your checks decides the message.

## yh3 | Partially auto-generated IDs | Medium
With `5-*` the client picks the time and you pick the sequence number.

- If the last entry has the same time, use its sequence plus one.
- Otherwise start at 0. The exception is time `0`, which starts at **1** because `0-0` is not allowed.

```wire
> XADD s 0-* a 1
< "0-1"
> XADD s 5-* a 1
< "5-0"
> XADD s 5-* a 1
< "5-1"
```

### What the test checks
- The three cases above, with a random time.
- A time smaller than the last entry's is still refused.

### Hints
- Turn the `*` into a real ID first, then run the same validation as before.

## xu6 | Fully auto-generated IDs | Medium
With a plain `*` you choose both halves: the current Unix time in milliseconds, and a sequence number using the rule from the last stage.

```wire
> XADD s * temp 21
< "1526919030474-0"
```

### What the test checks
- The ID looks like `<number>-<number>` and the time is the current time.
- The first entry has sequence 0, and a second entry gets a larger ID.

### Hints
- `SystemTime::now().duration_since(UNIX_EPOCH)?.as_millis()`
- If the last entry's time is later than your clock, keep that time and raise its sequence number. IDs must never go backwards.
- Two entries can land in the same millisecond. That is what the sequence number is for.

## zx1 | Query entries from stream | Medium
`XRANGE key start end` returns every entry between two IDs, with **both ends included**.

```wire
> XRANGE s 0-2 0-3
< [["0-2",["bar","baz"]],["0-3",["baz","foo"]]]
```

Each entry is an array of two things: the ID, and a flat array of its fields and values.

If an ID has no sequence part, use 0 for `start` and the largest possible number for `end`.

### What the test checks
- A range in the middle of a stream, and one that runs past the end.
- The nesting is exactly as shown.

### Hints
- The entries are sorted by ID already, so `entries.partition_point(|e| e.id < start)` finds the first one without looking at all of them.
- Write one function that turns an entry into a `Reply`. `XREAD` uses the same shape.

## yp1 | Query with - | Easy
`-` as the start means "from the very first entry".

```wire
> XRANGE s - 0-2
< [["0-1",["foo","bar"]],["0-2",["bar","baz"]]]
```

### What the test checks
- `XRANGE key - 0-3` returns everything up to and including `0-3`.

### Hints
- Parse `-` as the ID `(0, 0)`.

## fs1 | Query with + | Easy
`+` as the end means "to the very last entry".

```wire
> XRANGE s 0-2 +
< [["0-2",["bar","baz"]],["0-3",["baz","foo"]]]
```

### What the test checks
- `XRANGE key 0-2 +` returns everything from `0-2` on.
- `XRANGE key - +` returns the whole stream.

### Hints
- Parse `+` as `(u64::MAX, u64::MAX)`.

## um0 | Query single stream using XREAD | Medium
`XREAD STREAMS key id` returns the entries **after** an ID. This is how a reader says "I have seen everything up to here".

```wire
> XREAD STREAMS weather 0-0
< [["weather",[["0-1",["temp","21"]]]]]
```

There are two differences from `XRANGE`: the ID itself is not included, and the result is wrapped in one more array that names the stream.

### What the test checks
- All entries after `0-0`.
- Only the last entry when you read from the one before it.

### Hints
- Count the brackets in the example. Most mistakes here are one level of nesting.

## ru9 | Query multiple streams using XREAD | Medium
One `XREAD` can read several streams. All the keys come first, then all the IDs in the same order.

```wire
> XREAD STREAMS weather traffic 0-0 0-1
< [["weather",[["0-1",["temp","21"]]]],["traffic",[["0-2",["cars","9"]]]]]
```

### What the test checks
- Two streams in one command, each with its own starting ID, returned in the order they were asked for.

### Hints
- Split the arguments after `STREAMS` in half: the first half is keys, the second half IDs.
- Leave out streams that have nothing new. If none have anything, reply with a null array.

## bs1 | Blocking reads | Hard
`XREAD BLOCK <ms> STREAMS key id` waits for new entries when there are none yet. If the time runs out, it returns a null array.

```wire
A> XREAD BLOCK 1000 STREAMS weather 0-1
# A is waiting
B> XADD weather 0-2 temp 22
B< "0-2"
A< [["weather",[["0-2",["temp","22"]]]]]
```

### What the test checks
- The reader stays silent, then gets the new entry as soon as it is added.
- With nothing new, `*-1\r\n` arrives after the timeout and not before.

### Hints
- This is `BLPOP` again: check, wait on the `Condvar`, check again. There is no queue this time, because reading doesn't remove anything and every waiting client gets the entry.
- The time is in milliseconds here. For `BLPOP` it was seconds.

## hw1 | Blocking reads without timeout | Easy
`BLOCK 0` waits forever.

```wire
A> XREAD BLOCK 0 STREAMS weather 0-1
# one second passes, still waiting
B> XADD weather 0-2 temp 22
B< "0-2"
A< [["weather",[["0-2",["temp","22"]]]]]
```

### What the test checks
- There is no reply for a full second, and then the entry arrives when it is added.

### Hints
- Use an `Option<Instant>` as the deadline, with `None` for "no limit".

## xu1 | Blocking reads using $ | Easy
`$` stands for the last ID in the stream at this moment. It means "only things added after I asked".

```wire
A> XREAD BLOCK 0 STREAMS weather $
# A is waiting, older entries are ignored
B> XADD weather 0-2 temp 22
B< "0-2"
A< [["weather",[["0-2",["temp","22"]]]]]
```

### What the test checks
- Existing entries are not returned. The next new one is.
- With a timeout and nothing new, the reply is `*-1\r\n`.

### Hints
- Replace `$` with a real ID **once**, before you start to wait. If you look it up again after waking, the new entry is already the last one and you will miss it.
