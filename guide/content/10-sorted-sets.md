# Sorted Sets
A set of unique members, each with a score, always kept in order. Leaderboards are the classic example. The Geospatial section builds on this one.

Order is by score first. Members with the **same score** are ordered by name, byte by byte.

## ct1 | Create a sorted set | Easy
`ZADD key score member` adds a member and creates the set if needed. It returns how many members were **added**.

```wire
> ZADD scores 10.5 anna
< :1
```

### What the test checks
- `ZADD` on a new key returns `:1\r\n`.

### Hints
- Scores are `f64`.
- Keep two things: a `HashMap` from member to score, and the same pairs in order, in a `BTreeSet` or a sorted `Vec`. Update both together. Real Redis does the same with a hash table and a skip list.
- Sorting when a command needs the order works too, but it fails the speed check.
- Check that the score is a number before you create the key.

## hf1 | Add members | Easy
Adding a member that is already there only changes its score. That counts as 0 added.

```wire
> ZADD scores 20 ben
< :1
> ZADD scores 99 anna
< :0
```

### What the test checks
- New members return 1, and an updated one returns 0.
- Two score/member pairs in one command return 2.

### Hints
- `HashMap::insert` returns `None` only when the key is new.

## lg6 | Retrieve member rank | Medium
`ZRANK` returns a member's position, starting at 0 for the lowest score.

```wire
> ZADD z 100 foo 100 bar 20 baz
< :3
> ZRANK z baz
< :0
> ZRANK z bar
< :1
> ZRANK z foo
< :2
```

`bar` and `foo` have the same score, so their names decide.

### What the test checks
- Ranks in a set of five, including two with the same score.
- A missing member or key returns `$-1\r\n`.

### Hints
- `f64` isn't `Ord`, because of NaN. Sort with `a.1.total_cmp(&b.1).then_with(|| a.0.cmp(&b.0))`.

## ic1 | List sorted set members | Medium
`ZRANGE key start stop` returns members by position, with the same rules as `LRANGE`.

```wire
> ZRANGE z 0 1
< ["baz","bar"]
```

### What the test checks
- Normal ranges, a `stop` past the end, and the three empty cases: `start` past the end, `start` after `stop`, and a missing key.

### Hints
- If you have done lists, use the same range helper.

## bj4 | ZRANGE with negative indexes | Easy
`-1` is the member with the highest score.

```wire
> ZRANGE z -2 -1
< ["bar","foo"]
```

### What the test checks
- Negative `start`, negative `stop`, both, and a `start` before the beginning.

### Hints
- Use the range helper from `LRANGE`. It turns negative indexes into normal ones.

## kn4 | Count sorted set members | Very easy
`ZCARD` returns the number of members.

```wire
> ZCARD z
< :3
> ZCARD missing
< :0
```

### What the test checks
- The count, which doesn't change when a score is updated.
- 0 for a missing key.

### Hints
- This is the length of your member map. Return 0 when the key is missing.

## gd7 | Retrieve member score | Easy
`ZSCORE` returns a score as a bulk string.

```wire
> ZSCORE z baz
< "20"
> ZSCORE z nobody
< nil
```

### What the test checks
- Scores like `30.1` and `100.99` come back unchanged, and `20.0` comes back as `20`.
- A missing member or key returns `$-1\r\n`.

### Hints
- Rust's `format!("{}", score)` already writes `20` for `20.0` and `30.1` for `30.1`.

## sq7 | Remove a member | Easy
`ZREM` removes a member and returns how many were removed.

```wire
> ZREM z baz
< :1
> ZREM z baz
< :0
```

### What the test checks
- The member is gone from `ZRANGE`, and the others keep their order.
- Removing something that isn't there returns 0.

### Hints
- Remove the member from everything you keep, the map and the ordered list. Reply with an integer, 1 or 0.
