# Replication
One server, the **master**, takes the writes. Others, the **replicas**, connect to it and keep a copy. You will build both sides. This is the longest section, and the one that teaches the most.

Stages 1 to 7 and 13 to 15 test your server as a replica or on its own. In stages 8 to 12 and 16 to 18 it is the master.

## bw1 | Configure listening port | Easy
You will soon run several servers at once, so the port must be configurable with `--port`. Without the flag, keep using 6379.

```sh
./stage run --port 6380
./stage cli -p 6380 PING
```

### What the test checks
- Started with `--port <random port>`, your server accepts connections there.

### Hints
- `std::env::args()` gives you the flags. More are coming (`--replicaof`, `--dir`, `--appendonly`, ...) and each has one value, so put them all into a `HashMap<String, String>` in a `Config` struct.

## ye5 | The INFO command | Easy
`INFO replication` describes the server as `key:value` lines, all inside one bulk string. Only `role` is needed now.

```wire
> INFO replication
< "role:master"
```

### What the test checks
- The reply is a bulk string with the line `role:master`.

### Hints
- Reply with one bulk string that holds the text `role:master`. More lines follow later, separated by `\r\n`.

## hc6 | The INFO command on a replica | Medium
`--replicaof "<host> <port>"` starts your server as a replica of another one. Its role is then `slave`, the word Redis still uses in this output.

```wire
> INFO replication
< "role:slave"
```

### What the test checks
- Started with `--replicaof "127.0.0.1 <port>"`, `INFO replication` contains `role:slave`.

### Hints
- The host and port arrive as **one** argument with a space in it.

## xc1 | Initial replication ID and offset | Easy
A master identifies its data by a random **replication ID** of 40 characters, and by an **offset** that counts the bytes it has sent to replicas. Add both to `INFO`.

```wire
> INFO replication
< "role:master\r\nmaster_replid:8371b4fb1155b71f4a04d3e1bc3e18c4a990aeeb\r\nmaster_repl_offset:0"
```

### What the test checks
- `master_replid` has 40 letters and digits.
- `master_repl_offset` is `0`.

### Hints
- Separate the lines with `\r\n`.
- A fixed ID is fine for this project.

## gl7 | Send handshake (1/3) | Medium
When a replica starts, it connects to its master and introduces itself. Now **your server is the client**. The first message is a `PING`.

```wire
replica> PING
master< +PONG
```

### What the test checks
- Your server connects to the master and sends `PING` as a RESP array.

### Hints
- `TcpStream::connect((host, port))`, in its own thread, so that your replica can serve clients at the same time.
- Write the function that encodes a command as an array of bulk strings now. Propagation and the AOF need it too.

## eh4 | Send handshake (2/3) | Easy
Next, the replica sends two `REPLCONF` commands: the port it listens on, and what it is capable of. Wait for each answer before you send the next one.

```wire
replica> REPLCONF listening-port 6380
master< +OK
replica> REPLCONF capa psync2
master< +OK
```

### What the test checks
- `PING`, then both `REPLCONF` commands, in this order and with your real port.

### Hints
- Read the replies with the same buffered reader that you will keep using on this connection. A new `BufReader` can swallow bytes that belong to the next message.

## ju6 | Send handshake (3/3) | Easy
Last, the replica asks for the data. `PSYNC ? -1` means "I don't know your ID and I have nothing yet".

```wire
replica> PSYNC ? -1
master< +FULLRESYNC 8371b4fb1155b71f4a04d3e1bc3e18c4a990aeeb 0
```

### What the test checks
- All four commands, in order.

### Hints
- You can ignore the content of the `FULLRESYNC` line for now. An RDB file comes right behind it, and you will read that in stage 13 of this section.

## fj0 | Receive handshake (1/2) | Easy
Now switch sides. Your server is the master and a replica introduces itself. Answer `OK` to every `REPLCONF`.

```wire
replica> REPLCONF listening-port 6380
master< +OK
replica> REPLCONF capa psync2
master< +OK
```

### What the test checks
- `PING` returns `+PONG\r\n` and both `REPLCONF`s return `+OK\r\n`.

### Hints
- Match on `REPLCONF` and reply `+OK\r\n`. You don't need its arguments yet.

## vm3 | Receive handshake (2/2) | Easy
Answer `PSYNC` with your replication ID and offset 0. It is a simple string.

```wire
replica> PSYNC ? -1
master< +FULLRESYNC 8371b4fb1155b71f4a04d3e1bc3e18c4a990aeeb 0
```

### What the test checks
- The reply is `+FULLRESYNC <40 characters> 0\r\n`.

### Hints
- `format!("FULLRESYNC {id} 0")` as a simple string. The ID is the same one that `INFO` shows.

## cf8 | Empty RDB transfer | Medium
Straight after `FULLRESYNC`, the master sends a snapshot of its data as an RDB file. You may always send an empty one.

It looks like a bulk string **without** the `\r\n` at the end:

```text
$<length>\r\n<the bytes of the file>
```

### What the test checks
- A length, followed by exactly that many bytes that begin with `REDIS`.

### Hints
- The smallest valid file is the header, the end marker, and eight zero bytes in place of a checksum. That is 18 bytes.
- Send the `FULLRESYNC` line and the file from the same place, so that nothing can get between them.

```rust
const EMPTY_RDB: &[u8] = b"REDIS0011\xff\0\0\0\0\0\0\0\0";
```

## zn8 | Single-replica propagation | Medium
Every write on the master is now passed on to the replica, as the same RESP array the client sent, over the connection from the handshake. The replica does not answer.

```wire
client> SET foo 1
client< +OK
master> SET foo 1
```

### What the test checks
- Three `SET`s from a client reach the replica in order.
- A `GET` is **not** passed on.

### Hints
- After `PSYNC`, save a `try_clone()` of the socket in `State`.
- Send from the one place every write goes through, while you hold the lock. That keeps the order the same everywhere.
- Propagate only writes, and only when they succeed.

## hd5 | Multi-replica propagation | Medium
A master can have any number of replicas, and each gets every write.

```wire
client> SET foo 1
client< +OK
master to replica 1> SET foo 1
master to replica 2> SET foo 1
```

### What the test checks
- Three replicas each receive three `SET`s in order.

### Hints
- Use a `Vec` of sockets. If writing to one fails, remove it from the list and carry on.

## yg4 | Command processing | Hard
Back to being the replica. Read the RDB file, and then keep reading commands from the master and apply them. **Do not reply** to them.

```wire
master> SET foo 1
master> SET bar 2
client> GET foo
client< "1"
```

### What the test checks
- Three propagated `SET`s can be read from your replica with `GET`.
- Your replica sends nothing back to the master.

### Hints
- TCP is a stream of bytes, not of messages. The `FULLRESYNC` line, the RDB file and the first commands can all arrive in one `read`, and this test makes sure that they do. Use one `BufReader` for the whole connection.
- Read the RDB with `read_exact` for its stated length. There is no `\r\n` after it.
- Use the same `run` function as for clients, and drop the reply.

## xv6 | ACKs with no commands | Easy
The master sometimes asks its replicas how far they are, with `REPLCONF GETACK *`. This is the **only** command from the master that a replica answers.

```wire
master> REPLCONF GETACK *
replica> REPLCONF ACK 0
```

### What the test checks
- The answer is the array `REPLCONF`, `ACK`, `0`.

### Hints
- Answer `0` for now. The real number comes next.

## yd3 | ACKs with commands | Medium
The number in the ACK is an **offset**: how many bytes of commands the replica has processed since the RDB file. Count every command from the master, including `PING` and `REPLCONF GETACK` itself.

But answer *before* you add the current `GETACK`.

```wire
master> REPLCONF GETACK *
replica> REPLCONF ACK 0
# that GETACK was 37 bytes, and PING is 14
master> PING
master> REPLCONF GETACK *
replica> REPLCONF ACK 51
```

### What the test checks
- Three ACKs in a row, with a `PING` and two `SET`s in between, each with the exact byte count.

### Hints
- Have your parser also return how many bytes it used. Or encode the command again and take the length.
- Start counting after the RDB file.

## my8 | WAIT with no replicas | Easy
`WAIT <replicas> <timeout ms>` asks the master how many replicas have received all writes so far. Without replicas, the answer is 0, straight away.

```wire
> WAIT 0 60000
< :0
```

### What the test checks
- `:0\r\n` arrives immediately, not after 60 seconds.

### Hints
- Return the number of connected replicas without waiting. It is 0 here.

## tu8 | WAIT with no commands | Medium
If nothing has been written yet, every connected replica is up to date. Return how many there are, even if that differs from the number asked for.

```wire
# 7 replicas are connected
> WAIT 3 500
< :7
> WAIT 9 500
< :7
```

### What the test checks
- With a random number of replicas and no writes, `WAIT` returns that number each time.

### Hints
- Return straight away when your offset is 0.

## na2 | WAIT with multiple commands | Hard
Now there are writes. Ask the replicas with `REPLCONF GETACK *`, count those that have caught up, and reply when enough of them have, or when time runs out.

```wire
client> SET foo 123
client< +OK
client> WAIT 1 500
master> REPLCONF GETACK *
replica> REPLCONF ACK 31
client< :1
```

### What the test checks
- `WAIT 1 500` with one of three replicas answering returns 1.
- `WAIT 3 500` with only two answering returns 2 after the timeout.
- `WAIT 3 2000` returns 3 as soon as all have answered.

### Hints
- On the master, add up the bytes you propagate. At the start of `WAIT`, note this number: a replica has caught up when its ACK is at least that high.
- ACKs arrive on the **replica's** connection, in another thread. That thread should store the number in `State` and call `notify_all()`. `WAIT` sleeps on the `Condvar` with a deadline, as `BLPOP` does.
- The `GETACK` itself is sent to replicas, so it counts towards your offset too. Add it *after* you noted the target.
- An ACK gets no reply.
