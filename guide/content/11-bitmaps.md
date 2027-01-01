# Bitmaps
A bitmap isn't a new type. It is an ordinary string whose single bits you can read and write, which makes it a very small way to store millions of yes/no answers.

Bit 0 is the **leftmost** (highest) bit of the first byte:

```text
byte       0                 1
offset     0 1 2 3 4 5 6 7   8 9 10 11 12 13 14 15
"A" = 65   0 1 0 0 0 0 0 1
```

So for any offset, the byte is `offset / 8` and the mask is `0x80 >> (offset % 8)`.

## bq9 | Create a bitmap | Easy
`SETBIT key offset value` changes one bit and returns what it was **before**. A missing key starts out as all zeros.

```wire
> SETBIT seen 3 1
< :0
> SETBIT seen 3 0
< :1
```

### What the test checks
- Setting a bit in a new key returns 0. Clearing it again returns 1.

### Hints
- Store it as the same string type that `SET` uses. That saves you work in stages 3 and 4.
- Set with `byte |= mask`, clear with `byte &= !mask`.

## qj1 | Retrieve a bit | Easy
`GETBIT` reads one bit. Anything outside the string is 0.

```wire
> GETBIT seen 2
< :1
> GETBIT seen 5000
< :0
```

### What the test checks
- A set bit, a clear bit, an offset far past the end, and a missing key.

### Hints
- `bytes.get(index)` returns `None` past the end, so there is no panic.

## yj2 | Read a string as bits | Easy
`GETBIT` works on any string, including one that was written with `SET`.

```wire
> SET k A
< +OK
> GETBIT k 1
< :1
> GETBIT k 0
< :0
```

### What the test checks
- All eight bits of a random capital letter.

### Hints
- If the bits come out mirrored, you are counting from the right. Offset 0 is the highest bit.

## pk5 | Read bits as a string | Easy
It works the other way round as well: set bits, then `GET` the bytes.

```wire
> SETBIT k 1 1
< :0
> GET k
< "@"
```

### What the test checks
- Bit 1 alone gives `@`, and adding bit 7 gives `A`.
- Adding bit 0 gives the byte `C1`, which is **not valid UTF-8**. It has to come back unchanged.

### Hints
- If the last check fails, a value is passing through `String` somewhere. Keep values as `Vec<u8>` all the way.

## yf6 | Grow a bitmap | Medium
Setting a bit past the end makes the string longer and fills the gap with zeros. `STRLEN` returns the length in bytes.

```wire
> SETBIT k 1 1
< :0
> STRLEN k
< :1
> SETBIT k 10 1
< :0
> STRLEN k
< :2
```

### What the test checks
- The length grows to 2 and then 5 bytes, and older bits survive.
- Setting a bit near the start never makes the string shorter.
- `STRLEN` of a missing key is 0.

### Hints
- `if bytes.len() <= index { bytes.resize(index + 1, 0); }`. Without the `if`, `resize` can also shorten.

## nx3 | Count set bits | Medium
`BITCOUNT` counts the ones. With `start` and `end`, it looks only at those **bytes** (not bits), both included.

```wire
> SETBIT k 1 1
< :0
> SETBIT k 10 1
< :0
> BITCOUNT k
< :2
> BITCOUNT k 0 0
< :1
```

### What the test checks
- The whole string, single bytes, several bytes, a range that runs past the end, and a range completely outside.
- 0 for a missing key.

### Hints
- `bytes.iter().map(|b| b.count_ones()).sum::<u32>()`
- The range helper from `LRANGE` fits here too.

## hv4 | AND two bitmaps | Medium
`BITOP AND dest key1 key2` combines two bitmaps, stores the result under a new key, and returns its length in bytes.

```wire
> BITOP AND both monday tuesday
< :1
```

### What the test checks
- Only bits that are set in both sources are set in the result.

### Hints
- The key that changes is the **second** argument here, not the first. Remember that wherever you track written keys.

## dk2 | AND bitmaps of different lengths | Medium
If one source is shorter, treat its missing bytes as zeros. The result is as long as the **longest** source.

```wire
> BITOP AND dest two-bytes one-byte
< :2
```

### What the test checks
- The length is 2, and bits in the second byte are 0.

### Hints
- `bytes.get(i).copied().unwrap_or(0)` gives you the padding without copying.

## fr8 | OR two bitmaps | Easy
`BITOP OR` sets a bit if it is set in either source. The padding rule is the same.

```wire
> BITOP OR either monday tuesday
< :1
```

### What the test checks
- Equal lengths, and different lengths where the longer source's second byte survives.

### Hints
- Use the same function as for `AND`, and pass the operation in: `|a, b| a | b`.
