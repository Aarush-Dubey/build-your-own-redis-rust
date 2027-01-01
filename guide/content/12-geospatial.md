# Geospatial Commands
Places on a map, stored in a sorted set. The trick is to fold longitude and latitude into a single number, the score. **Do Sorted Sets first.**

Redis always puts **longitude first**, the opposite of what most maps show.

## zt4 | Respond to GEOADD | Easy
`GEOADD key longitude latitude member` adds a place and returns how many were added. For now, just reply.

```wire
> GEOADD places 2.2944692 48.8584625 Paris
< :1
```

### What the test checks
- `GEOADD` returns `:1\r\n`.

### Hints
- Reply with the integer `:1\r\n`. Storing the place comes two stages later.

## ck3 | Validate coordinates | Easy
Refuse positions outside these limits. The limits themselves are allowed.

- Longitude: -180 to 180
- Latitude: -85.05112878 to 85.05112878

```wire
> GEOADD places 200 100 Nowhere
< -ERR invalid longitude,latitude pair 200.000000,100.000000
```

### What the test checks
- Both corner positions are accepted.
- A bad longitude gives an error that contains "longitude", and a bad latitude one that contains "latitude".

### Hints
- The message above names both, so it is right in every case.
- Latitude doesn't go to 90 because the web map projection stretches to infinity at the poles.

## tn5 | Store a location | Easy
Store the place in a sorted set under the same key. Use 0 as the score for now.

```wire
> GEOADD places 2.2944692 48.8584625 Paris
< :1
> ZRANGE places 0 -1
< ["Paris"]
```

### What the test checks
- `ZRANGE` shows the member.

### Hints
- Call the same function as `ZADD`. Both commands then work on the same data.

## cr3 | Calculate location score | Hard
Turn the two coordinates into one 52-bit number:

1. Scale each one to a whole number from 0 to 2^26, based on where it lies between its limits. Cut off the fraction.
2. **Interleave** the bits. Latitude goes to the even positions (0, 2, 4, ...) and longitude to the odd ones (1, 3, 5, ...).

```wire
> GEOADD places 2.2944692 48.8584625 Paris
< :1
> ZSCORE places Paris
< "3663832614298053"
```

Places that are close together usually get similar scores. That is why this is useful in a sorted set.

### What the test checks
- The exact score of six cities, including some west of Greenwich and south of the equator.

### Hints
- `let y = ((lat + 85.05112878) / 170.10225756 * 67108864.0) as u64;` (67108864 is 2^26)
- To interleave, loop over 26 bits. It is clear, and fast enough.
- An `f64` holds whole numbers up to 2^53 exactly, so the score fits.
- `format!("{}", score)` never uses scientific notation for an `f64`, which is what you want here.

```rust
fn spread(v: u64) -> u64 {
    (0..26).map(|i| ((v >> i) & 1) << (2 * i)).sum()
}
let score = spread(y) | (spread(x) << 1);
```

## xg4 | Respond to GEOPOS | Easy
`GEOPOS key member ...` returns one position per member, as longitude and latitude in bulk strings. A missing member gives a null **array**. The numbers may still be anything.

```wire
> GEOPOS places Paris Atlantis
< [["0","0"],nil-array]
```

### What the test checks
- One element for each member asked for, in order, with `*-1\r\n` for missing ones.
- For a missing key, all of them are null arrays.

### Hints
- Build one reply per requested member: an array of two bulk strings, or `*-1\r\n` if it is missing.
- Treat a missing key like an empty set, so that each member gives `*-1\r\n`.

## hb5 | Decode coordinates | Hard
Undo the calculation: pull the bits apart, scale back, and return the real position. A score stands for a small rectangle, so return its **centre**.

```wire
> ZADD places 3663832614298053 Paris
< :1
> GEOPOS places Paris
< [["2.294471561908722","48.85846255040141"]]
```

### What the test checks
- Six cities, accurate to a millionth of a degree.

### Hints
- Take every second bit: the even ones are latitude, the odd ones longitude.
- Centre: `-180.0 + (x as f64 + 0.5) / 67108864.0 * 360.0`, and the same idea for latitude.
- The result differs slightly from what was added, by less than a metre. Redis does the same.

## ek6 | Calculate distance | Medium
`GEODIST key a b` returns the distance in metres, as a bulk string with four decimals. Use the **haversine** formula, which treats the Earth as a sphere.

```text
h = sin²((lat2 - lat1) / 2) + cos(lat1) * cos(lat2) * sin²((lon2 - lon1) / 2)
distance = 2 * 6372797.560856 * asin(sqrt(h))
```

```wire
> GEODIST places Munich Paris
< "682477.7582"
```

### What the test checks
- Three pairs of cities, accurate to a few centimetres.

### Hints
- Convert degrees with `to_radians()` first.
- Use exactly this Earth radius. The common 6371000 gives a visibly different result.
- Calculate with the *decoded* positions.
- If either place is missing, reply with a null bulk string.

## rm9 | Search within radius | Hard
`GEOSEARCH` returns every member within a distance of a point.

```wire
> GEOSEARCH places FROMLONLAT 2 48 BYRADIUS 500 km
< ["Paris","London"]
```

### What the test checks
- Searches that find one, two and no places, in metres and kilometres. The order doesn't matter.

### Hints
- Go through all members and keep those that are close enough. Real Redis uses the scores to skip most of them, which you can try later.
- Units: `m` is 1, `km` is 1000, `mi` is 1609.34 and `ft` is 0.3048.
