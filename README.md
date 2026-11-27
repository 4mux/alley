# Alley

Alley (Alley Kitty) is an IDE in one [kitty](https://sw.kovidgoyal.net/kitty/)
window, all of it nvim: on the left the file tree over a terminal; beside them
the open file (images too, drawn by kitty); then AI panes (claude by default),
three side by side, more in rows under them, each carrying on its own
conversation. Linux and macOS; `make install` sets up kitty, nvim and the rest.

    make install                # kitty and nvim if missing, and the `alley` command
    alley                       # the session open last, as it was left
    alley main.c                # a file, in its repository
    alley work.json             # a VS Code style workspace

`make help` lists the make targets.

## Docs

- [docs/usage.md](docs/usage.md): install, run, settings, keys, what it uses
- [docs/workspace.md](docs/workspace.md): what `alley TARGET` opens, and how a
  workspace file is read
- [docs/design.md](docs/design.md): how it works
- [AGENTS.md](AGENTS.md): for anyone changing the code

Alley's icon is the [Neovim logo](https://neovim.io/logos/) by Jason Long,
licensed under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/).
