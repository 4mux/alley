# AGENTS.md

For anyone, person or agent, changing Alley. Read [README.md](README.md) and
[docs/design.md](docs/design.md) first.

## Files

| file | |
|---|---|
| `alley` | the launcher, POSIX sh: finds a python, runs `alley.py` |
| `alley.py` | everything else: opening, the panes, their layout, the keys, sessions |
| `kitty.conf` | laid over the user's own; the keys call `alley --key` |
| `icon/` | Alley's icon, the Neovim logo, as kitty looks for one in its config folder (`kitty.app.png`; `kitty.app-128.png` for X11) |
| `editor/` | Alley's own nvim, the editor pane: `init.lua` (the finder, the search: mini.pick; git: mini.diff, mini.git); `alley.vim`, its colours; `alley.lua`, the tree (nvim-tree), opening files, tabs, language servers (nvim-lspconfig) |
| `shell/` | the terminals' prompt (and an AI pane's shell): `bashrc`, and `zsh/` for zsh's `ZDOTDIR` |
| `install.sh` | `make install`'s work |
| `Makefile` | `help`, `install`, `uninstall`, `run`, `test` |
| `tests/` | `test_logic.py` without kitty; `test_kitty.py` in a real kitty |
| `docs/` | usage, workspace, design |

## Rules

- **kitty and Alley's nvim are required**, both set up by `make install`:
  nvim is the editor and its tree, so there is no other editor to fall back
  on. `alley.py` uses the python standard library alone, and must run on
  kitty's built-in python (`kitty +launch`) as well as any `python3`: no
  curses, no third-party modules. Shell scripts are POSIX sh. Anything else
  (git, the AI command, a language's server) is optional, with a fallback
  when absent.
- **Linux and macOS.** No `/proc`, no GNU-only flags (`readlink -f`, `sed -i`
  without a suffix), no `setsid` command. On macOS, `/usr/bin/python3` and
  `/usr/bin/git` are stubs until Xcode's tools are installed: never call them
  unchecked.
- **kitty 0.42 and later**, the oldest Alley is made and tested on (its
  tests start kitty hidden). Use only remote-control commands and options
  0.42 has. Messages carry the version `[0, 14, 2]`, as kitty refuses clients newer
  than itself.
- **Panes move once.** A change and its resizes go to kitty in one `burst`,
  planned by `plan()` on the split tree as it will be. Never resize step by
  step.
- **The panes stay.** The editor pane is never closed or split; the last AI
  pane and the last terminal are never closed.
- **Plain code.** One function, one job; a new kind of pane is a role and a
  rule in `plan()`, not branches everywhere. Comments say why. Nothing left
  unused.

## Docs

Each fact lives in one place: how to use it in `docs/usage.md`, what a target
opens in `docs/workspace.md`, how it works in `docs/design.md`. A change that
makes a doc untrue mends it in the same commit.

## Checking a change

`make test` before every commit; `kitty +launch tests/run.py` too when the
change touches what kitty's built-in python runs. A new behaviour gets its
test: logic in `test_logic.py`; what only a real kitty shows in
`test_kitty.py`, which starts a throwaway Alley (shells in the AI panes),
drives it through its socket, by typing into the editor pane (`send-text`; a
click at column `x`, row `y` is `\x1b[<0;<x>;<y>M` and its release the same
ending in `m`) and through nvim's socket (`nvim_remote`), and counts the
layouts a change passes through: one, never one in between.

By hand, the same way: `ALLEY_DEBUG=1 ALLEY_AI=sh ./alley <folder> &` (with
`ALLEY_DEBUG` it stays in the foreground, so its pid is kitty's), then from python
`KITTY_LISTEN_ON=unix:/tmp/alley-<its pid>` and `import alley`. Stop it by its
own pid; never kill kitty processes by name, the user's own are running.
