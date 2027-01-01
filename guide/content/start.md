## What you are building
A Redis server in Rust, from an empty TCP listener to replication, persistence and geospatial search. You write the code. This guide says what each stage needs, and a tester on your computer checks it. Nothing is sent anywhere.

The work is split into 124 small stages. Each is one commit, so your git history shows how the server grew, and you can go back to any point.

## What you need
- **Rust**, from [rustup.rs](https://rustup.rs). Check it with `cargo --version`.
- **Python 3.9 or newer**, which runs the tester. Check it with `python3 --version`.
- **Git**, which records your progress.

You don't need Redis itself. A small client is included. The tester was made on macOS and should also run on Linux. On Windows, use [WSL](https://learn.microsoft.com/windows/wsl/install).

## Do your first stage
1. Open a terminal in the project folder and see where you are:

```sh
./stage status
```

2. Read the stage on this page. Start with [Bind to a port](#jm1).
3. Write the code in `src/main.rs`.
4. Test it. This builds your server, starts it, and talks to it like a real client.

```sh
./stage test
```

5. When it passes, commit it. The next stage then becomes the current one, here and in the terminal.

```sh
./stage submit
```

That is the whole loop: read, write, test, submit. If your code already covers several stages, submit them together with the number of the last one, for example `./stage submit 3`.

## What gets tested
Every stage has up to three kinds of check, and its page lists them all:

- **The basics** of the stage, as described in its text.
- **Edge cases**: split packets, missing arguments, wrong types, many clients at once, a server that is killed and started again.
- **Speed**: waiting clients that use the processor, and commands that get slower as the data grows. These look for wasted work, not for a fast computer.

`./stage test` always runs the earlier stages as well. If a change breaks one of them, you see which, and nothing can be submitted until it works again.

## When a test fails
The terminal and the page of the stage both show what went wrong, what was expected, and how to fix it:

```text
Stage 6: Implement the SET & GET commands

What went wrong
  The reply has the right content but the wrong type. It is a simple string (starts with `+`), and it should be a bulk string (starts with `$`).
  Last command sent: GET foo

Expected
  "bar"
  bytes: "$3\r\nbar\r\n"

Your server sent
  bar
  bytes: "+bar\r\n"

How to fix it
  - Write `$<length in bytes>\r\n`, then the bytes, then `\r\n`.
```

Below that are the steps that led there, and anything your server printed with `println!`, so use it freely.

Keep this page open while you work. It updates by itself after every test and submit.

## Try your server by hand
Start it in one terminal:

```sh
./stage run
```

Talk to it from another:

```sh
./stage cli SET foo bar
```

Without a command, `./stage cli` stays open and lets you type one after another. Open two of them to try blocking commands or Pub/Sub. Stop your server with Ctrl-C before you run the tests, because both use port 6379.

## RESP in five minutes
RESP is the language that Redis clients and servers speak. The first byte of a message is its type, and every line ends with `\r\n`.

| Type | Looks like | Used for |
|---|---|---|
| Simple string | `+OK\r\n` | Short status replies |
| Error | `-ERR unknown command\r\n` | Anything that went wrong |
| Integer | `:42\r\n` | Counts and lengths |
| Bulk string | `$3\r\nbar\r\n` | Values. The number is the length in bytes |
| Array | `*2\r\n` and then 2 items | Commands, lists of results |
| Null bulk string | `$-1\r\n` | "There is no such value" |
| Null array | `*-1\r\n` | Timeouts and cancelled transactions |

A client always sends a command as an array of bulk strings. Type one to see its bytes:

<!--encoder-->

## How to organise your code
You don't need a plan for all 124 stages, but three decisions early on save a lot of rewriting.

**Use threads and one lock.** Give each client a thread, and keep all shared data in one `State` behind an `Arc<Mutex<State>>`. Real Redis runs one command at a time, and a single lock gives you the same guarantee. Transactions then come almost for free. `tokio` also works, but it adds a second thing to learn.

**Make commands return a reply.** One function takes the state and a command and returns a `Reply`. It never touches the socket. Clients, transactions, replicas and the append-only file can then all use it.

```rust
fn run(st: &mut State, cmd: &[Vec<u8>]) -> Reply
```

**Send every write through one place.** Waking up blocked clients, `WATCH`, the append-only file and replication all need to know that something was written. If there is one place for it, each becomes a few lines.

When `main.rs` gets long, this split works well:

| File | Contains | From stage |
|---|---|---|
| `resp.rs` | Reading commands, writing replies | [ECHO](#qq0) |
| `state.rs` | The data, and looking up keys with expiry | [Expiry](#yz1) |
| `commands.rs` | One function per command | [Lists](#mh6) |
| `client.rs` | One connection: transactions, subscriptions, login | [Transactions](#pn0) |
| `config.rs` | Flags and `CONFIG GET` | [Replication](#bw1) |
| `replication.rs`, `rdb.rs`, `aof.rs` | One part each | their section |

## Which order?
Top to bottom works well. After Basics you can choose, with two exceptions: do Transactions before Optimistic Locking, and Sorted Sets before Geospatial.

Hardest are blocking commands, replication and RDB parsing. If you get stuck, do another section and come back. To work outside the normal order, give a number: `./stage test 51` and `./stage submit 51`.

## All commands

| Command | What it does |
|---|---|
| `./stage guide` | Opens this page |
| `./stage status` | Shows your progress |
| `./stage test` | Tests the current stage and all earlier ones |
| `./stage test 12` | The same, up to stage 12. Also `lists` or `all` |
| `./stage test 12 --only` | Tests just that stage |
| `./stage test --skip-speed` | Leaves out the speed checks |
| `./stage submit` | Tests, then commits your code. It never pushes |
| `./stage run` | Builds and starts your server |
| `./stage cli` | Talks to your server |

`submit` commits `src`, `tests`, `Cargo.toml` and `Cargo.lock`, and nothing else. Your progress is stored in the commit messages, so if you check out an older commit, your progress goes back with it.
