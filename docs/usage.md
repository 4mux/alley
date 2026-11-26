# Using Alley

## Install

    make install                # or, without make: sh install.sh

1. Installs kitty if it is missing, by kitty's own installer:
   `~/.local/kitty.app` on Linux, `/Applications/kitty.app` on macOS.
2. Links `alley` into `~/.local/bin`, or `PREFIX/bin` with
   `make install PREFIX=...`. If that folder is not on `PATH`, adds it in the
   shell's startup file: `~/.zshrc`; `~/.bashrc` (Linux) or `~/.bash_profile`
   (macOS); else `~/.profile`.
3. Lists the optional tools below, found or missing.

Running it again changes only what is missing. `make uninstall` removes the
link; the `PATH` line stays.

## Run

    alley                       # the current folder
    alley ~/code                # a folder
    alley ~/code/main.c         # a file: its repository, the file open
    alley ~/work.json           # a workspace file

What each opens: [workspace.md](workspace.md). `alley` opens its window,
maximized, and gives the prompt back at once. `make run WS=... AI=...` does the same from the
repo.

## Test

    make test

The logic tests run anywhere; the rest drive a throwaway Alley in a real kitty
and are skipped without a display. They run on the python Alley uses.

## Settings

Environment variables, read when Alley starts:

| variable | default | |
|---|---|---|
| `ALLEY_AI` | `claude` | the command in the AI panes |
| `ALLEY_EDITOR` | `nvim`, `vim` or `vi`, the first found | the editor panel's command; arguments allowed |
| `ALLEY_DEBUG` | unset | set: `alley` stays attached to the shell until its window closes, with kitty's log and failures to read kitty's state printed there |

## What it uses

Only kitty is required. The rest is used when present:

| | present | absent |
|---|---|---|
| `python3` | runs Alley | kitty's built-in python runs it |
| `nvim` | files open in the running panel by its socket | `vim`, then `vi`: the file is typed in as `:e` |
| `git` | ignored files drawn faint | nothing drawn faint |
| `ALLEY_AI`'s command | runs in the AI panes | the panes drop to a shell |

On macOS, `/usr/bin/python3` and `/usr/bin/git` count only once Xcode's
command-line tools are installed; before that they are stubs that ask to
install them.

## The panes

- **Tree**, left, full height.
- **AI panes**, right, side by side; one at the start.
- **Terminals**, along the bottom; the oldest follows the tree's selection
  ([workspace.md](workspace.md#where-the-terminal-goes)) while it sits at a
  bare shell prompt.
- **Editor panel**, beside the tree, opened by a file and closed by quitting the
  editor; opening a file puts the focus on it. One at a time: another file
  opens in the same panel. An image (png,
  jpg, gif, webp, bmp, tiff) is shown there instead, drawn by kitty, until
  q, Esc or Enter; with the editor open, it shows over the editor, and the key
  returns to it.

After any change the panes take these sizes: the tree 34 columns; the editor
panel 55% of the rest; the terminals 30% of the height; panes side by side
share equally.

The tree is never closed or split, and the last AI pane and the last terminal
are never closed: the close key does nothing there. `exit` never closes a pane
either: a terminal starts a new shell, an AI pane goes AI, shell, AI.

## Keys

In the tree:

| key | |
|---|---|
| click, Enter, `l`, → | open or close a folder; click or Enter opens a file in the editor panel |
| `h`, ← | close the folder, or go to the parent |
| `j` `k`, ↓ ↑, wheel | move |
| PgDn PgUp, `g` `G`, Home End | a page; the top, the bottom |
| `.` | show dot-files |
| `r` | look again (after a `.gitignore` changes) |
| `L` | every pane back to its size |

Anywhere:

| key | |
|---|---|
| ctrl+shift+enter (macOS: cmd+enter) | a new pane after the last of the focused kind: an AI pane from an AI pane, else a terminal |
| ctrl+w, ctrl+shift+w (macOS: cmd+w, shift+cmd+d) | close the focused pane |
| ctrl+shift+z | the focused pane full screen, and back |
| ctrl+shift+0 | every pane back to its size |

kitty's keys for moving panes (ctrl+shift+f, b, \`, l) are off. ctrl+w goes to
kitty, not the program in the pane: in bash and most input boxes alt+backspace
deletes a word instead.
