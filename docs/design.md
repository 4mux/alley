# How Alley works

All of it is in `alley.py`, run through the launcher `alley`. Written against
kitty 0.32, the oldest kitty it is meant for; where a newer kitty would make
something simpler, the reason is noted.

## Start

1. `alley` (POSIX sh) finds a python: `python3`, unless it is macOS's stub;
   else `kitty +launch`, kitty's built-in one, from `PATH` or where kitty's
   installer puts it. It follows symlinks to find its own folder.
2. `alley.py` resolves the target ([workspace.md](workspace.md)): a plain file
   becomes its repository plus the file to open. It writes a kitty session
   file, sets `ALLEY_DIR` (its folder), `ALLEY_SOCKET` and `ALLEY_AI`, and
   replaces itself with kitty, maximized: the user's own `kitty.conf`, then the repo's.
   exec keeps the pid, so kitty's socket, `/tmp/alley-<kitty pid>`, is known
   before kitty starts. Unless `ALLEY_DEBUG` is set, it first forks away from
   the shell, which gets its prompt back, with kitty's log sent nowhere.
3. The session opens three panes: the tree, one AI pane, one terminal. Each
   runs in a loop, so nothing in it ends for good.
4. The tree measures its cell in pixels, adds AI panes up to `AI_PANES` (one),
   lays every pane out, takes focus, and opens the file if there is one. kitty
   0.32 splits only beside the active window, which a session file cannot
   choose, so further AI panes are added from the tree.

The same script serves the session and the keys through commands starting
`--` (`alley --tree`, `--key`, `--viewer`, `--layout`), so no file or folder
name can be taken for one.

## Panes

Each pane carries a kitty user var `role`: `tree`, `ai`, `term` or `viewer`.
Titles are no use, as shells change them. A pane opened another way counts as
a terminal. The oldest terminal is the one that follows the tree.

## Talking to kitty

`alley.py` speaks kitty's remote-control protocol on its socket itself, rather
than running `kitten @` (about 65 ms each): one command and its answer, or a
burst of commands without answers. Messages carry an old version number,
because kitty refuses clients newer than itself.

The socket: `KITTY_LISTEN_ON` in panes; `ALLEY_SOCKET` in the processes the
keys start, which kitty does not give `KITTY_LISTEN_ON`; failing both, the
parent's pid, since that parent is kitty.

## Layout

`ls` gives kitty's split tree: each split's direction, its ratio, and its two
sides. `plan()` works out each split's ratio from the panes in it:

- the split with the tree on its left side: the tree 34 columns, or, with the
  editor panel open, the tree and the panel 55% of the rest
- a split with only terminals below: those 30% of the height
- any other: by panes side by side (or one above another), so three AI panes
  get a third each

A split moves only by resizing a window inside it with no split of the same
direction between, and one resize step moves it by one cell plus a pixel of
the whole window, clamped to 10-90%. So the step is worked out from the cell
size the tree measured, and the panes land in one move. A new pane goes after
the last pane of its kind, not beside the focused one: splitting a middle pane
would make a split with no window directly inside, which no resize can reach.

## One move per change

Each change and the resizes it calls for go to kitty in one message, which
kitty applies together, so the panes redraw once at their final sizes.

- **Open** (a file, a pane): the resizes are planned for the split tree as it
  will be (`foresee_split`) and sent with the launch.
- **Close**: kitty takes a pane away only after its program has exited, 20 to
  45 ms on. The resizes are sent the moment that program exits, through
  windows that move the same split before and after the removal, so they land
  right either way (`settle`). The editor panel, closing itself, hands that to
  a forked copy that learns of the exit by a pipe: its pid would linger until
  kitty reaps it, which is when kitty removes the pane.

## Keys

`kitty.conf` maps the close and new-window keys to `alley --key close|new`, run
in the background. kitty 0.32 cannot make a key depend on the focused pane,
so `key` reads the focus and applies the rules: never the tree; never the last
AI pane or terminal; a new pane after the last of its kind. After a close,
focus goes to the nearest pane of the same kind, or the tree after the editor
panel; kitty's own choice can be the tree, where the next close does nothing.
The keys that move panes are off: moving the leftmost AI pane back would swap
it with the tree, and 0.32 has no way to bar that for one pane only.

## The tree

Drawn with plain terminal codes, not curses, which not every python has. Each
frame is written whole between kitty's synchronized-update marks, and only when
it changed. Folders are read again every 2 seconds while idle. Which names git
ignores is asked once per folder and again when the folder changes.

The terminal follows the selection 0.25 s after it stops moving, only when its
foreground process is a shell, by typing end, space, ctrl-u (bash rings at
ctrl-u on an empty line), ` cd -- '<folder>'` and ctrl-l, which clears the
screen. The leading space keeps the cd out of bash's history.

## The editor panel

nvim is started listening on `/tmp/alley-<kitty pid>.nvim`, and later files
are handed to it there. vim and vi get `:e <file>` typed in, with what vi
would expand escaped.

An image is drawn by `kitten icat`, which comes with kitty, fitted to the pane.
A panel showing images listens on the fifo `/tmp/alley-<kitty pid>.view`: an
image handed there replaces the one shown, any other file turns the panel into
the editor. An image asked for while the editor is open goes to a kitty
overlay over it (`role` `overlay`, outside the layout), closed by a key.

## Limits

- In kitty's stack layout (ctrl+shift+z) nothing is resized.
- The sizes and counts are constants at the top of `alley.py`: `TREE_COLS`,
  `VIEWER_SHARE`, `FOLLOW_SHARE`, `AI_PANES`; the hidden names, `HIDE`.
