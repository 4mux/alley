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
3. Gives Alley its nvim: the `nvim` on `PATH` if it is 0.12 or later, else
   nvim's own latest release, kept in `~/.local/share/alley/nvim` (not on
   `PATH`: the user's own nvim stays as it is). And its plugins, at fixed
   releases, with `git`: nvim-tree (the tree), mini.nvim (the finder, the
   search, git) and nvim-lspconfig (the language servers), in its own
   folder, `~/.local/share/alley-nvim`.
4. For Python's language server, installs `jedi-language-server` in an
   environment of Alley's own, `~/.local/share/alley/venv`, with the `python3`
   there is: nothing lands in the system's python. Without a `python3` (macOS:
   until `xcode-select --install`), or one that makes no environments (Debian,
   Ubuntu: `sudo apt install python3-venv`), it says so, and Python goes
   without.
5. On Linux, adds Alley to the desktop's apps
   (`~/.local/share/applications/alley.desktop`), which also gives its
   window Alley's icon where the desktop takes icons from there (GNOME).
6. Lists the optional tools below, found or missing.

Running it again changes only what is missing. `make uninstall` removes the
link, the desktop entry, Alley's nvim, its plugins and python environment;
kitty and the `PATH` line stay.

Alley's window has its own icon (`icon/`), on macOS in the Dock and on Linux
on the window; the user's own kitty keeps kitty's. macOS's Dock keeps its
cached icon after Alley quits; to refresh it:
`rm /var/folders/*/*/*/com.apple.dock.iconcache; killall Dock`.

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

- the AI panes, as many, in the columns they were in, each in its folder,
  with its name if it has one
  (a workspace's `ai`: [workspace.md](workspace.md#a-workspace-file)) and,
  with claude, carrying on its own conversation (below);
- the terminals, each in its folder;
- the editor with the files it had open, the one in front first.

What no longer exists is left out. The sessions are kept in
`~/.local/state/alley` (`$XDG_STATE_HOME/alley`); deleting a file there starts
that target afresh. `alley FILE` reopens the file's repository with FILE in
front.

### The AI panes' conversations

With claude (`ALLEY_AI`'s default; also a command starting with `claude`,
or a path to it, with options of its own: `claude --model opus`), each AI
pane has a conversation of its own, which follows it:

- **A new pane** (the first time, or ctrl+shift+enter) starts a new
  conversation, under an id Alley gives it (`claude --session-id ID`).
- **Once claude has it** (its transcript, `~/.claude/projects/*/ID.jsonl`, or
  under `$CLAUDE_CONFIG_DIR`), the pane resumes it whenever claude starts
  there again (`claude --resume ID`): after claude exits and the shell it drops
  to exits too, and when Alley reopens. Each pane resumes its own, so two
  panes in one folder never take the same conversation, as
  `claude --continue` would. With no transcript of it (never made, or
  deleted since), the pane starts a new conversation under the same id, as
  the first time.
- **A pane closed** takes its conversation out of Alley, not out of claude:
  `claude --resume ID`, or claude's `/resume` picker, still opens it.
- **Starting afresh** (the target's session file deleted) gives every pane a
  new conversation, or for a workspace with an `ai` list, those it names
  again; the old ones stay in claude.
- **Conversations you already have** come in through a workspace's `ai`
  list, each entry's `resume` the id of one
  ([workspace.md](workspace.md#a-workspace-file)), the first time the
  workspace opens.

The ids are in the target's session file, under `ai`, each pane's `sid`.
A conversation should run in one claude at a time: before Alley resumes one,
close it wherever else it is open. Any other `ALLEY_AI` runs as it is, its
panes keeping nothing between runs.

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
| `ALLEY_TREE_WIDTH` | `40` | the tree's width in columns (20 at least) |
| `ALLEY_START_AS` | `maximized` | how the window starts: `maximized`, `normal`, `fullscreen`, `minimized` or `hidden` (the tests' choice: out of sight, and never taking the focus) |
| `ALLEY_DEBUG` | unset | set: `alley` stays attached to the shell until its window closes, with kitty's log and failures to read kitty's state printed there |

## What it uses

kitty and Alley's nvim (0.12 or later) are required, both set up by
`make install`: nvim is the editor and its tree, and Alley does not start
without it. The rest is used when present:

| | present | absent |
|---|---|---|
| `python3` | runs Alley | kitty's built-in python runs it |
| `git` | the editor's plugins installed (the tree among them); changes shown in the tree and the editor | none of those |
| `rg` (ripgrep) | the search as you type, anywhere | as you type in a git repository; elsewhere, asked first |
| a language's server (`clangd`, `rust-analyzer`, `gopls`, `typescript-language-server`, `lua-language-server`, `bash-language-server`; Python's from `make install`) | go to definition in that language | none there |
| `ALLEY_AI`'s command | runs in the AI panes | the panes drop to a shell |

On macOS, `/usr/bin/python3` and `/usr/bin/git` count only once Xcode's
command-line tools are installed; before that they are stubs that ask to
install them.

## The panes

- **Editor**, left: Alley's nvim, the tree on its left. With the tree alone
  it is 40 columns wide; opening a file widens it, the file beside the tree
  and as wide as a column of AI panes, and closing the last narrows it
  again. The tree shows the workspace's folder, follows the file in front,
  and leaves out dot-files and a few folders ([workspace.md](workspace.md)).
  Folders have yellow icons and names in the text's colour; what git sees
  changed is coloured, git's letter at the right edge: teal `M` changed (and
  a folder or repository holding a change), green `A` staged, grey `?`
  untracked, red `D` deleted or `U` in conflict, blue `R` renamed; what git
  ignores is faint, `!`. A click opens a file and leaves you in the tree;
  Enter or a double click takes you to it. An image (png, jpg, gif, webp,
  bmp, tiff) opens as a file does, beside the tree in a tab of its own,
  drawn by kitty and fitted to the room.
- **AI panes**, right, full height, side by side up to three; one at the
  start. More go under them, filling a second row from the left (the 4th
  under the 1st, the 5th under the 2nd), then a third.
- **Terminal**, under the editor, as wide as it, 30% of the height: kitty's
  own, starting in the workspace's folder. `exit` starts a new shell. It
  follows the tree: a quarter of a second after the selection
  stops, it goes to the top of the git repository holding it (no higher than
  the workspace's folder it is in), or outside one to its folder, while it
  sits at a bare prompt; the move clears its screen and stays out of the
  shell's history (bash with `HISTCONTROL` holding `ignorespace`, as
  Ubuntu's `ignoreboth` does; zsh with `setopt HIST_IGNORE_SPACE`). In bash and zsh the
  prompt is the repository's name in cyan, its branch in white, then `$`
  (outside a repository, the folder's name), set after the user's own
  `~/.bashrc` or `~/.zshrc`; other shells keep their own. Two of git's short
  forms come too, unless those files have them: `gst` (`git status`) and
  `groh` (`git reset --hard @{u}`: back to the branch's upstream, the work
  there thrown away).

  The editor in detail:

  nvim in Alley is Alley's own: the user's nvim config, a distribution such as
  LazyVim, its plugins and history stay out. It numbers the lines and colours the code in Alley's
  theme, the language recognised from the file. The open files are tabs along
  its top: the one in front lit, `●` on one with changes not saved, a file's
  folder shown where two share a name; a click on a tab goes to it, the close
  key closes the one in front (asking first if it has changes; the last one
  leaves the tree alone); ctrl+pageup and ctrl+pagedown go to the tab before
  and after. In a
  file whose language has a server installed
  (Python's comes with `make install`; others: [What it uses](#what-it-uses)),
  ctrl+click or `gd` on a name goes to where it is defined, in this file or
  another, and ctrl+o comes back; holding ctrl, the mouse underlines the names
  it passes over that have a definition to go to. For Python, a project's
  `.venv`, `venv` or `$VIRTUAL_ENV` is used, so what it has installed is found
  too. macOS: cmd+click cannot do it; terminals tell programs of shift, alt
  and ctrl only.

  Git, in nvim: a file's changes against what git has staged show on its
  line numbers as they are made (green added, cyan changed, red where lines
  went); `]h` and `[h` move between them, `ghgh` stages the one under the
  cursor, `gHgh` undoes it. Space, then g, and a menu lists the rest:

  | keys | |
  |---|---|
  | space g d | the changes, shown inline (again: hidden) |
  | space g b | who wrote each line, beside the file |
  | space g l | the history of the line under the cursor, or of the lines selected |
  | space g h | the history of this file |
  | space g p | this file as it was one commit ago |
  | space g s | the commit under the cursor (in the blame or a history): its changes |

  `:Git` runs any git command in the file's repository, its output in a
  split (`:Git diff`, `:Git commit`: the message in a buffer, saved and
  closed to commit).

The window has Alley's own theme: its colours are in `kitty.conf` (laid over
the user's own, for Alley's window only), the editor's in `editor/alley.vim`.
Its lines are 40% taller than the font (`modify_font cell_height` there).

After any change, the window's own size too (another monitor, unmaximized,
the font's size), the panes take these sizes: the editor 40 columns, with a
file open as much again as a column of AI panes; the terminals 30% of the
height under it; panes side by side, or one above another, share equally.

To size them otherwise, drag a border between two panes (kitty 0.46 and
later), or press ctrl+shift+r (macOS: cmd+r) for kitty's resizing mode. A pane
sized so stays so until Alley lays the panes out again: the window's size
changes, a pane opens or closes, a file opens in the editor or its last one
closes, or ctrl+shift+0.

The editor pane is never closed or split (the close key closes its file in
front), and the last AI pane and the last terminal are never closed: the
close key does nothing there. `exit` never closes a pane either: a terminal
starts a new shell, an AI pane goes AI, shell, AI.

## Keys

In the tree (nvim-tree; `g?` lists all its keys):

| key | |
|---|---|
| click | open a file beside the tree, staying in the tree; open or close a folder |
| Enter, `o`, double click | open a file and go to it |
| `a` | a new file there (a name ending in `/`: a folder) |
| `r` | rename |
| `d` | delete |
| `x` `c` `p` | cut, copy, paste |
| `H` | dot-files shown or hidden |
| `R` | look again |

Anywhere:

| key | |
|---|---|
| ctrl+shift+enter (macOS: cmd+enter) | a new pane of the focused kind where it goes: an AI pane from an AI pane, else a terminal (under the last) |
| ctrl+w, ctrl+shift+w (macOS: cmd+w, shift+cmd+d) | close the focused pane; in the editor, the file in front, its tab, asking first about changes not saved (the last: the tree alone) |
| ctrl+shift+z | the focused pane full screen, and back |
| ctrl+shift+0 | every pane back to its size |
| ctrl+alt+p | find a file of the workspace by name |
| ctrl+alt+f | search the workspace's files for a text |

The finder (ctrl+alt+p) and the search (ctrl+alt+f) are the editor's own
picker (mini.pick), floating in the editor. The finder lists the files of the
workspace's folders (with several, only with `rg`; without it, all of the
folder holding them), what git ignores left out; the search, the lines
holding what is typed, as it is typed (with `rg`, or in a git repository;
elsewhere it asks for the text first). Typing narrows the list; ↑ ↓ (or
ctrl+n, ctrl+p) move; Enter opens the file beside the tree, at the line for
the search; Esc leaves.

kitty's keys for moving panes (ctrl+shift+f, b, \`, l) are off. Outside the
editor, ctrl+w goes to kitty, not the program in the pane: in bash and most
input boxes alt+backspace deletes a word instead. In the editor, ctrl+w is no
window command of nvim's.
