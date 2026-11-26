# Alley

Alley (Alley Kitty) is an IDE made of [kitty](https://sw.kovidgoyal.net/kitty/)
panes: a file tree on the left, an AI pane (claude by default) on the right
over a terminal that follows the tree, and an editor panel that opens beside
the tree when a file is clicked; images are shown by kitty itself. Linux and
macOS; only kitty is required.

    make install                # kitty if missing, and the `alley` command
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
