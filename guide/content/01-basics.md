# Basics
A TCP server that speaks the Redis protocol and remembers keys. Everything later builds on the parser and the shared state you write here, so these seven stages are worth doing carefully.

## jm1 | Bind to a port | Very easy
Redis is a server: it waits on a TCP port and clients connect to it. The default port is **6379**.

Make your program listen on `127.0.0.1:6379` and keep running.

### What the test checks
- Your program is still running after it starts.
- Something accepts a connection on port 6379.

### Hints
- `TcpListener::bind("127.0.0.1:6379")` opens the port. `listener.incoming()` gives you each connection as it arrives.
- If you see "address already in use", another copy of your server is still running.

## rg2 | Respond to PING | Very easy
`PING` is how a client asks "are you there?". The answer is `PONG`.

Clients and servers talk in **RESP**, where the first byte tells you the type. A reply that starts with `+` is a *simple string*, and every line ends with `\r\n`.

For now you can ignore what the client sent and always write the same seven bytes.

```wire
> PING
< +PONG
```

### What the test checks
- After one `PING`, it receives exactly `+PONG\r\n`.

### Hints
- You have to read before you reply. `stream.read(&mut buffer)` returns how many bytes arrived.
- Write bytes, not a `String`: `stream.write_all(b"+PONG\r\n")`.

## wy1 | Respond to multiple PINGs | Easy
A client keeps its connection open and sends many commands over it. Right now you answer once; now answer for as long as the client stays.

Put the read and the write in a loop. Leave the loop only when `read` returns `0`, which means the client hung up.

```wire
> PING
< +PONG
> PING
< +PONG
```

### What the test checks
- One connection sends `PING` three times and gets `+PONG\r\n` each time.

### Hints
- A `loop` body must end in `()`. If you write `Ok(())` as its last line, Rust reports *mismatched types*. Use `return Ok(());` at the point where you want to stop.

```rust
loop {
    let n = stream.read(&mut buffer)?;
    if n == 0 {
        return Ok(()); // the client disconnected
    }
    stream.write_all(b"+PONG\r\n")?;
}
```

## zu2 | Handle concurrent clients | Medium
With one loop, the second client waits until the first one leaves. Real servers talk to many clients at the same time.

Give every connection its own thread. The main thread goes straight back to accepting.

```wire
A> PING
A< +PONG
B> PING
B< +PONG
A> PING
A< +PONG
```

### What the test checks
- Three clients stay connected together and take turns sending `PING`. Everyone is answered.

### Hints
- `std::thread::spawn(move || ...)` runs a closure on a new thread. `move` hands the stream over to it.
- Handle errors inside the thread. One client disconnecting badly must not stop the server.
- You could use `tokio` instead. Threads are simpler to follow, and they are enough for every stage here.

```rust
for stream in listener.incoming().flatten() {
    std::thread::spawn(move || {
        if let Err(e) = handle_client(stream) {
            eprintln!("client error: {e}");
        }
    });
}
```

## qq0 | Implement the ECHO command | Medium
`ECHO` returns its argument, so now you have to understand what the client sent. This is the stage where you write your **RESP parser**.

A command arrives as an *array of bulk strings*: `*2` means two items follow, and `$4` means the next item is four bytes long.

```wire
> ECHO hey
< "hey"
```

Parse the command into a `Vec<Vec<u8>>`, match on the first item, and reply with a bulk string. `PING` has to keep working, so it becomes a second arm of the same `match`.

From here on, a client can also send something wrong. Reply with an error and keep the connection open:

```wire
> ECHO
< -ERR wrong number of arguments for 'echo' command
> FOO
< -ERR unknown command 'FOO'
```

If the bytes aren't valid RESP at all, close that one connection.

### What the test checks
- `ECHO` with a random word returns that word as a bulk string.
- Lowercase `echo` works, and so does an argument with spaces in it.

### Hints
- Command names are case-insensitive. Compare with `to_ascii_uppercase()`.
- Wrap the stream in a `BufReader`. Use `read_until(b'\n', ..)` for the `*` and `$` lines, and `read_exact` for the data.
- Keep arguments as bytes, not `String`. Redis values can hold any byte, and bitmaps will need that.
- TCP delivers bytes, not messages. One command can arrive in several reads, and one read can hold several commands. A single `BufReader`, created once per connection, handles both.
- Check every length before you use it. Redis refuses bulk strings above 512 MB. `vec![0; len]` with an enormous `len` ends the whole program, not only the thread.
- An empty line from `read_line` means that the client has left. That isn't an error.
- Write a `Reply` type now, with one function that turns it into bytes. You will use it in every later stage.

```rust
enum Reply {
    Simple(String),
    Error(String),
    Int(i64),
    Bulk(Vec<u8>),
    Array(Vec<Reply>),
    Null,      // $-1\r\n
    NullArray, // *-1\r\n
}
```

## la7 | Implement the SET & GET commands | Medium
Time to store something. `SET key value` saves a value and `GET key` returns it.

```wire
> SET foo bar
< +OK
> GET foo
< "bar"
> GET missing
< nil
```

A key that does not exist gives a **null bulk string**, `$-1\r\n`. It is not the same as an empty string.

### What the test checks
- `SET` replies `+OK\r\n`, and `GET` returns the value.
- A second client sees what the first one saved.
- Setting a key again replaces its value.
- `GET` on a missing key returns `$-1\r\n`.

### Hints
- Check the number of arguments before you use `cmd[1]`. If a thread panics while it holds the lock, the `Mutex` is **poisoned**, and then `lock().unwrap()` panics for every other client as well.
- All threads need the same `HashMap`. Share it as `Arc<Mutex<State>>`, and clone the `Arc` for each thread.
- Use a `State` struct with the map inside, not a bare map. It will grow.
- Don't hold the lock while you read from a client or write to one, or a slow client stops everyone else.

```rust
#[derive(Default)]
struct State {
    db: HashMap<Vec<u8>, Vec<u8>>,
}

let state = Arc::new(Mutex::new(State::default()));
```

## yz1 | Expiry | Medium
A key can have a time limit. `PX` gives it in milliseconds and `EX` in seconds. After that, the key behaves as if it never existed.

```wire
> SET foo bar PX 100
< +OK
> GET foo
< "bar"
# 0.2 seconds later
> GET foo
< nil
```

### What the test checks
- A key with `PX 100` is there immediately and gone after 200 ms.
- A key with `ex 100` is still there. Option names are case-insensitive too.

### Hints
- Store the value with an `Option<SystemTime>` for its expiry.
- You don't need a background cleaner. Check the time when a key is read, and remove it if it is too late.
- Put that check in **one** lookup function, and have every command use it.
- A plain `SET` removes an old expiry.
- Read all the options before you change anything, so that a bad one leaves the old value alone.
- Use `SystemTime`, not `Instant`: RDB files store expiry as Unix time.
