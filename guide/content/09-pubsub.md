# Pub/Sub
Clients subscribe to channels, and whoever publishes to a channel reaches all of them at once. Nothing is stored: if you aren't listening, you miss it.

For the first time, your server sends data to clients that didn't just ask for something.

## mx3 | Subscribe to a channel | Easy
`SUBSCRIBE` registers the client for a channel. The reply has three parts: the word `subscribe`, the channel, and how many channels this client now follows.

```wire
> SUBSCRIBE news
< ["subscribe","news",1]
```

### What the test checks
- The array above, where the count is an integer and not a string.

### Hints
- The reply is an array with two bulk strings and an integer. Your `Reply::Array` can hold different types.

## zc8 | Subscribe to multiple channels | Easy
The count is per client, and subscribing to the same channel twice doesn't raise it.

```wire
> SUBSCRIBE news
< ["subscribe","news",1]
> SUBSCRIBE sport
< ["subscribe","sport",2]
> SUBSCRIBE sport
< ["subscribe","sport",2]
```

### What the test checks
- The sequence above, for two clients, each with its own count.

### Hints
- A `HashSet` in the `Client` struct handles the duplicates.

## aw8 | Enter subscribed mode | Medium
A client with at least one subscription may only use a few commands: `SUBSCRIBE`, `UNSUBSCRIBE`, `PSUBSCRIBE`, `PUNSUBSCRIBE`, `PING`, `QUIT` and `RESET`. Everything else is an error.

```wire
> SUBSCRIBE news
< ["subscribe","news",1]
> GET foo
< -ERR Can't execute 'get': only (P|S)SUBSCRIBE / (P|S)UNSUBSCRIBE / PING / QUIT / RESET are allowed in this context
```

### What the test checks
- `SET`, `GET` and `ECHO` return an error with `ERR Can't execute '<command>'`, the command in lowercase.
- `SUBSCRIBE` still works, and other clients aren't affected.

### Hints
- Check for this before the normal commands: if the client has subscriptions and the command isn't in the short list, return the error.
- Put the command name into the message in lowercase.

## lf1 | PING in subscribed mode | Easy
In subscribed mode, `PING` has a different reply: an array of `pong` and an empty string.

```wire
> SUBSCRIBE news
< ["subscribe","news",1]
> PING
< ["pong",""]
```

### What the test checks
- The subscribed client gets the array.
- Other clients still get `+PONG\r\n`.

### Hints
- Check whether the client has subscriptions. If so, reply with an array of two bulk strings, and the second one is empty: `$0\r\n\r\n`.

## hf2 | Publish a message | Easy
`PUBLISH channel message` returns how many clients are subscribed to that channel. Delivery comes in the next stage.

```wire
> PUBLISH news hello
< :2
```

### What the test checks
- The right number for channels with two, one and no subscribers.

### Hints
- The publisher runs in a different thread, so subscriptions must be in the shared `State`: a map from channel to its subscribers.
- Give each client a unique ID, so you can find it again when it unsubscribes or disconnects.

## dn4 | Deliver messages | Hard
Now send the message to every subscriber: an array with `message`, the channel and the text.

```wire
A> SUBSCRIBE news
A< ["subscribe","news",1]
B> PUBLISH news hello
B< :1
A< ["message","news","hello"]
```

### What the test checks
- Every subscriber of the channel gets the message.
- Clients that follow other channels get nothing.

### Hints
- Store a `try_clone()` of each subscriber's socket in the shared map. The publishing thread writes to it directly.
- Write each message with a single `write_all`. If two threads write in small pieces, their bytes can mix.
- If a write fails, that subscriber is gone. Remove it.

## ze9 | Unsubscribe | Medium
`UNSUBSCRIBE` removes one channel. The reply shows how many are left.

```wire
> UNSUBSCRIBE news
< ["unsubscribe","news",1]
```

### What the test checks
- After unsubscribing, the client gets nothing more from that channel, but still gets messages from its others.
- Unsubscribing from a channel it never followed gives a normal reply and leaves the count alone.

### Hints
- At zero subscriptions the client leaves subscribed mode, and all commands work again.
- Clean up when a client disconnects, too.
