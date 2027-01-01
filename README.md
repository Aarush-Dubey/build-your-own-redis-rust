# Build your own Redis in Rust

A hands-on guide in 124 small stages, from an empty TCP listener to replication, persistence and geospatial search. You write the code, and a tester on your own computer checks it. No account, and nothing is sent anywhere.

![A failed stage, with what went wrong, what was expected and how to fix it](docs/failure.png)

## Start

You need [Rust](https://rustup.rs), Python 3.9 or newer, and Git. It was made and tested on macOS, and should also run on Linux and on Windows with [WSL](https://learn.microsoft.com/windows/wsl/install). If it doesn't, please open an issue.

1. Click **Use this template**, then **Create a new repository**, and clone your new repository.
2. In its folder, open the guide:

```sh
./stage guide
```

3. Read the stage, write your code in `src/main.rs`, and test it:

```sh
./stage test
```

4. When it passes, commit it and go on to the next stage:

```sh
./stage submit
```

The guide stays open next to your editor and updates by itself after every test.

## What you get

- **124 stages in 13 parts**: basics, lists, streams, transactions, optimistic locking, replication, RDB files, append-only files, Pub/Sub, sorted sets, bitmaps, geospatial commands and authentication.
- **227 checks**: the basics of each stage, 80 edge cases such as split packets and many clients at once, and 23 speed checks that find commands that get slower as the data grows.
- **Help when a test fails**: what went wrong, the exact bytes that were expected and sent, and how to fix it.
- **Your history as a record**: each stage is one commit. If a change breaks an earlier stage, the tester says so.

## Commands

| Command | What it does |
|---|---|
| `./stage guide` | Opens the guide |
| `./stage status` | Shows your progress |
| `./stage test` | Tests the current stage and all earlier ones |
| `./stage submit` | Tests, then commits your code. It never pushes |
| `./stage run` | Builds and starts your server |
| `./stage cli` | Talks to your server |

## Putting the guide on a website

The whole guide is one file, `guide/index.html`, and it works without a server. To read it online, upload that file to any web host, or turn on GitHub Pages in the settings of your repository. Progress and test results only show in the copy on your computer.

## Changing the guide

The texts are in `guide/content`, and the checks are in `guide/tester`. After a change to either, run `python3 guide/build.py` to rebuild `guide/index.html`. If you find a mistake, please open an issue.

The checks were tried on a small server made for that purpose. They have not been compared with a real Redis server yet.

## Credits

The order and the names of the stages follow the ["Build your own Redis" challenge](https://github.com/codecrafters-io/build-your-own-redis) by CodeCrafters, which is available under the MIT License, Copyright (c) 2022 CodeCrafters. The explanations, the tester and the page were written for this project. It is independent, and not affiliated with CodeCrafters or Redis.

## License

[MIT](LICENSE)
