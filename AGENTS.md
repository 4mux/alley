# AGENTS.md

For anyone, person or agent, changing Alley. Read [README.md](README.md) and
[docs/design.md](docs/design.md) first.

## Files

| file | |
|---|---|
| `alley` | the launcher, POSIX sh: finds a python, runs `alley.py` |
| `alley.py` | opening: the target, the workspace, kitty with Alley's nvim in it; the AI panes' command (claude's conversations); the keys' way into nvim |
| `kitty.conf` | laid over the user's own: the window's look, and the keys passed on to nvim |
| `icon/` | Alley's icon, the Neovim logo, as kitty looks for one in its config folder (`kitty.app.png`) |
| `editor/` | Alley's own nvim, the whole window: `init.lua` (the finder, the search: mini.pick; git: mini.diff, mini.git); `alley.vim`, its colours; `panes.lua`, the panes (nvim's windows), their layout, the keys, the session; `alley.lua`, the tree (nvim-tree), opening files, images, tabs, language servers (nvim-lspconfig) |
| `shell/` | the shells' prompt (the terminal under the tree, an AI pane's shell): `bashrc`, and `zsh/` for zsh's `ZDOTDIR` |
| `install.sh` | `make install`'s work |
| `Makefile` | `help`, `install`, `uninstall`, `run`, `test` |
| `tests/` | `test_logic.py` without kitty; `test_kitty.py` in a real kitty |
| `docs/` | usage, workspace, design |

## Rules

- **kitty and Alley's nvim are required**, both set up by `make install`.
  `alley.py` uses the python standard library alone, and must run on kitty's
  built-in python (`kitty +launch`) as well as any `python3`: no curses, no
  third-party modules. Shell scripts are POSIX sh. Anything else (git, the AI
  command, a language's server) is optional, with a fallback when absent.
- **Linux and macOS.** No `/proc`, no GNU-only flags (`readlink -f`, `sed -i`
  without a suffix), no `setsid` command. On macOS, `/usr/bin/python3` and
  `/usr/bin/git` are stubs until Xcode's tools are installed: never call them
  unchecked.
- **kitty 0.42 and nvim 0.12 and later**, the oldest Alley is made and
  tested on (its tests start kitty hidden). Use only options they have.
- **nvim lays the panes out.** Panes are nvim's windows, each of a kind
  (`vim.w.alley`); their sizes come from `layout()` in `editor/panes.lua`
  (`wincmd =`, then the tree and its terminal their own), never set one by one.
- **The panes stay.** The keys never close the tree, its terminal, or the
  last AI pane; the window for files goes with the last file.
- **Plain code.** One function, one job; a new kind of pane is a kind and a
  rule in `editor/panes.lua`, not branches everywhere. Comments say why.
  Nothing left unused.

## Docs

Each fact lives in one place: how to use it in `docs/usage.md`, what a target
opens in `docs/workspace.md`, how it works in `docs/design.md`. A change that
makes a doc untrue mends it in the same commit.

## Checking a change

`make test` before every commit; `kitty +launch tests/run.py` too when the
change touches what kitty's built-in python runs. A new behaviour gets its
test: logic in `test_logic.py`; what only a real kitty shows in
`test_kitty.py`, which starts a throwaway Alley (shells in the AI panes) and
drives it through its nvim's socket: the keys as nvim takes them
(`nvim_input`), the mouse too (`nvim_input_mouse`), and what shows read back
from nvim (its windows, buffers, highlights).

By hand, the same way: `ALLEY_DEBUG=1 ALLEY_AI=sh ./alley <folder> &` (with
`ALLEY_DEBUG` it stays in the foreground, so its pid is kitty's), then from python
`ALLEY_NVIM=/tmp/alley-<its pid>.nvim` and `import alley` (`alley.nvim_remote`).
Stop it by its own pid; never kill kitty processes by name, the user's own are
running.
