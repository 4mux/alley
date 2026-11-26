# Using Alley

## Install

    make install                # or, without make: sh install.sh

1. Installs kitty if it is missing or older than 0.42, by kitty's own
   installer: `~/.local/kitty.app` on Linux, `/Applications/kitty.app` on
   macOS, linked into the same `bin` as `alley` so that it comes before an
   older kitty on `PATH`.
2. Links `alley` into `~/.local/bin`, or `PREFIX/bin` with
   `make install PREFIX=...`. If that folder is not on `PATH`, adds it in the
   shell's startup file: `~/.zshrc`; `~/.bashrc` (Linux) or `~/.bash_profile`
   (macOS); else `~/.profile`.
3. Gives Alley its nvim: the `nvim` on `PATH` if it is 0.11.3 or later, else
   nvim's own latest release, kept in `~/.local/share/alley/nvim` (not on
   `PATH`: the user's own nvim stays as it is). And its two plugins, at fixed
   releases, with `git`: mini.nvim (the finder, the search) and
   nvim-lspconfig (the language servers), in its own folder,
   `~/.local/share/alley-nvim`.
4. For Python's language server, installs `jedi-language-server` in an
   environment of Alley's own, `~/.local/share/alley/venv`, with the `python3`
   there is: nothing lands in the system's python. Without a `python3` (macOS:
   until `xcode-select --install`), or one that makes no environments (Debian,
   Ubuntu: `sudo apt install python3-venv`), it says so, and Python goes
   without.
5. Lists the optional tools below, found or missing.

Running it again changes only what is missing. `make uninstall` removes the
link, Alley's nvim, its plugins and python environment; kitty and the `PATH`
line stay.

## Run

    alley                       # the session open last; the first time, the current folder
    alley .                     # the current folder
    alley ~/code                # a folder
    alley ~/code/main.c         # a file: its repository, the file open
    alley ~/work.json           # a workspace file

What each opens: [workspace.md](workspace.md). `alley` opens its window,
maximized, and gives the prompt back at once. `make run WS=... AI=...` does the same from the
repo.

### Sessions

Each folder, file or workspace reopens as it was left, however the window
closed (it is saved every 5 seconds, so the last few may be missed):

- the AI panes, as many, each in its folder and, with claude, carrying on
  its own conversation;
- the terminals, as many, each in the folder it was in (not what was on its
  screen, nor what ran there);
- the editor panel with the files it had open, the one in front first (with
  an editor other than nvim, the last file opened from the tree);
- the tree's open folders, its selection, and dot-files shown or not.

What no longer exists is left out. The sessions are kept in
`~/.local/state/alley` (`$XDG_STATE_HOME/alley`); deleting a file there starts
that target afresh. `alley FILE` reopens the file's repository with FILE in
front.

## Test

    make test

The logic tests run anywhere; the rest drive a throwaway Alley in a real kitty,
its window hidden, so they never cover the screen or take the focus, and are
skipped without a display or a kitty older than 0.42. They run on the python Alley uses.

## Settings

Environment variables, read when Alley starts:

| variable | default | |
|---|---|---|
| `ALLEY_AI` | `claude` | the command in the AI panes |
| `ALLEY_EDITOR` | `nvim`, `vim` or `vi`, the first found, set up by Alley | the editor panel's command, run as it is; arguments allowed |
| `ALLEY_START_AS` | `maximized` | how the window starts: `maximized`, `normal`, `fullscreen`, `minimized` or `hidden` (the tests' choice: out of sight, and never taking the focus) |
| `ALLEY_DEBUG` | unset | set: `alley` stays attached to the shell until its window closes, with kitty's log and failures to read kitty's state printed there |

## What it uses

Only kitty is required. The rest is used when present:

| | present | absent |
|---|---|---|
| `python3` | runs Alley | kitty's built-in python runs it |
| `nvim` | the editor (Alley's own, from `make install`): files handed to it by its socket, tabs, the finder and the search, language servers | `vim`, then `vi`: the file is typed in as `:e`; no finder or search |
| `git` | changes shown in the tree; ignored files drawn faint; the editor's plugins installed | neither; no finder or search |
| `rg` (ripgrep) | the search as you type, anywhere | as you type in a git repository; elsewhere, asked first |
| a language's server (`clangd`, `rust-analyzer`, `gopls`, `typescript-language-server`, `lua-language-server`, `bash-language-server`; Python's from `make install`) | go to definition in that language | none there |
| `ALLEY_AI`'s command | runs in the AI panes | the panes drop to a shell |

On macOS, `/usr/bin/python3` and `/usr/bin/git` count only once Xcode's
command-line tools are installed; before that they are stubs that ask to
install them.

## The panes

- **Tree**, left, full height. What git sees changed is drawn in colour with
  git's letter at the right edge: `M` changed and `R` renamed (cyan), `A`
  added and `?` untracked (green), `D` deleted and `U` in conflict (red);
  inside an untracked folder, everything is `?`. A folder holding a change is
  cyan with a `●`. A repository is bold: green when clean, cyan with a `●`
  when not. Ignored files are grey.
- **AI panes**, right, side by side; one at the start.
- **Terminals**, along the bottom; the oldest follows the tree's selection
  ([workspace.md](workspace.md#where-the-terminal-goes)) while it sits at a
  bare shell prompt. In bash and zsh the prompt is the repository's name in
  cyan, its branch in white, then `$` (outside a repository, the folder's
  name), set after the user's own `~/.bashrc` or `~/.zshrc`; other shells keep
  their own.
- **Editor panel**, beside the tree, opened by a file and closed by quitting the
  editor; opening a file puts the focus on it. One at a time: another file
  opens in the same panel. An image (png, jpg, gif, webp, bmp, tiff) is shown
  there instead, drawn by kitty, until q, Esc or Enter; with the editor open,
  it shows over the editor, and the key returns to it.

  nvim in Alley is Alley's own: the user's nvim config, a distribution such as
  LazyVim, its plugins and history stay out (set `ALLEY_EDITOR` to run an
  editor as it is). It numbers the lines and colours the code in Alley's
  theme, the language recognised from the file. The open files are tabs along
  its top: the one in front lit, `●` on one with changes not saved, a file's
  folder shown where two share a name; a click on a tab goes to it, on its `×`
  closes it (asking first if it has changes; the last one closes the panel);
  ctrl+pageup and ctrl+pagedown go to the tab before and after. The tree
  follows it: going to another file of the workspace, by a jump or otherwise,
  selects it in the tree. In a file whose language has a server installed
  (Python's comes with `make install`; others: [What it uses](#what-it-uses)),
  ctrl+click or `gd` on a name goes to where it is defined, in this file or
  another, and ctrl+o comes back; holding ctrl, the mouse underlines the names
  it passes over that have a definition to go to. For Python, a project's
  `.venv`, `venv` or `$VIRTUAL_ENV` is used, so what it has installed is found
  too. macOS: cmd+click cannot do it; terminals tell programs of shift, alt
  and ctrl only.

  vim keeps the user's vimrc, with line numbers and Alley's colours unless it
  says otherwise; vi runs as it is.

The window has Alley's own theme: its colours are in `kitty.conf` (laid over
the user's own, for Alley's window only), the tree's in `alley.py` (`THEME`).
Its lines are 40% taller than the font (`modify_font cell_height` there).

After any change, the window's own size too (another monitor, unmaximized,
the font's size), the panes take these sizes: the tree 34 columns; the editor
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
| `r` | look again, git included (after a `.gitignore` changes) |
| `L` | every pane back to its size |

Anywhere:

| key | |
|---|---|
| ctrl+shift+enter (macOS: cmd+enter) | a new pane after the last of the focused kind: an AI pane from an AI pane, else a terminal |
| ctrl+w, ctrl+shift+w (macOS: cmd+w, shift+cmd+d) | close the focused pane; in the editor panel (nvim), the file in front, its tab, and the panel with the last one, asking first about changes not saved |
| ctrl+shift+z | the focused pane full screen, and back |
| ctrl+shift+0 | every pane back to its size |
| ctrl+alt+p | find a file of the workspace by name |
| ctrl+alt+f | search the workspace's files for a text |

The finder (ctrl+alt+p) and the search (ctrl+alt+f) are the editor's own
picker (mini.pick), floating in the editor panel, which opens for them when
closed. The finder lists the files of the workspace's folder (the first, in
a workspace of several), what git ignores left out; the search, the lines
holding what is typed, as it is typed (with `rg`, or in a git repository;
elsewhere it asks for the text first). Typing narrows the list; ↑ ↓ (or
ctrl+n, ctrl+p) move; Enter opens the file, at the line for the search, and
the tree follows; Esc leaves.

kitty's keys for moving panes (ctrl+shift+f, b, \`, l) are off. ctrl+w goes to
kitty, not the program in the pane: in bash and most input boxes alt+backspace
deletes a word instead.
