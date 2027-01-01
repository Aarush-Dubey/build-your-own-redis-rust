# Authentication
Until now, anyone who could connect could do everything. Here you add users and passwords. There is only one user, called `default`.

The password itself is never stored, only its **SHA-256 hash**.

## jn4 | Respond to ACL WHOAMI | Easy
`ACL WHOAMI` returns the name of the current user.

```wire
> ACL WHOAMI
< "default"
```

### What the test checks
- The bulk string `default`.

### Hints
- `ACL` has subcommands, so match on the second word as well.

## gx8 | Respond to ACL GETUSER | Easy
`ACL GETUSER default` describes a user as a flat array of names and values. Start with `flags` and an empty array.

```wire
> ACL GETUSER default
< ["flags",[]]
```

### What the test checks
- The reply starts with `flags`, followed by an array.

### Hints
- The reply is an array with two items: the bulk string `flags`, and an empty array `*0\r\n`.

## ql6 | The nopass flag | Easy
A new server has no password, and the `nopass` flag says so.

```wire
> ACL GETUSER default
< ["flags",["nopass"]]
```

### What the test checks
- The flags contain `nopass`.

### Hints
- Put the bulk string `nopass` into the inner array.

## pl7 | The passwords property | Easy
Add a second pair: `passwords` and the list of password hashes, which is empty for now.

```wire
> ACL GETUSER default
< ["flags",["nopass"],"passwords",[]]
```

### What the test checks
- `passwords` is followed by an empty array, and `nopass` is still there.

### Hints
- The outer array now has four items: `flags`, its array, `passwords`, and its array.

## uv9 | Setting default user password | Medium
`ACL SETUSER default >secret` adds a password. The `>` isn't part of it. Store the SHA-256 hash in lowercase hex, and remove the `nopass` flag.

```wire
> ACL SETUSER default >mypassword
< +OK
> ACL GETUSER default
< ["flags",[],"passwords",["89e01536ac207279409d4de1e5253e01f4a1769e696db0d6062ca9b8f56767c8"]]
```

### What the test checks
- `nopass` is there before and gone afterwards.
- The hash of a random password is right.

### Hints
- Rust's standard library has no SHA-256. Run `cargo add sha2`, which downloads the crate the first time.
- To write bytes as hex, use `format!("{b:02x}")` for each one.
- From a terminal, `./stage cli ACL SETUSER default '>mypassword'` needs the quotes. Without them, the shell takes `>` as "write to a file".

## hz3 | The AUTH command | Medium
`AUTH username password` logs in. Hash what was sent and compare it with what you stored.

```wire
> AUTH default wrong
< -WRONGPASS invalid username-password pair or user is disabled.
> AUTH default mypassword
< +OK
```

### What the test checks
- A wrong password gives an error that starts with `WRONGPASS`, without `ERR` in front.
- The right one gives `+OK\r\n`.

### Hints
- The error starts with `-WRONGPASS`, without `ERR`.
- Hash the password you received the same way as in `SETUSER`, and compare the two texts.

## nm2 | Enforce authentication | Medium
Once a password is set, **new** connections must log in before they can do anything. Connections that were already open stay logged in.

```wire
A> ACL SETUSER default >secret
A< +OK
A> ACL WHOAMI
A< "default"
# B connects after that
B> ACL WHOAMI
B< -NOAUTH Authentication required.
```

### What the test checks
- The client that set the password can carry on.
- A new client gets an error that starts with `NOAUTH`.

### Hints
- Decide once, when a client connects: `authenticated = no password is set`. Keep this in the `Client` struct.

## ws7 | Authenticate using AUTH | Medium
Put it together: a new client is refused, logs in, and can then use every command.

```wire
> PING
< -NOAUTH Authentication required.
> AUTH default secret
< +OK
> PING
< +PONG
```

### What the test checks
- `PING` and `SET` are refused before `AUTH`, and work after it.

### Hints
- Do this check first, before transactions, subscribed mode and everything else. `AUTH` is the only command that gets past it.
