# How Alley works

All of it is in `alley.py`, run through the launcher `alley`, and the editor's
part in `editor/`. It needs kitty 0.42 or later (`KITTY_MIN`), the oldest it
is made and tested on; `open_alley` refuses an older one. Much of it was
written against kitty 0.32: where these notes name 0.32, the way taken then
still works, and a newer kitty may allow a simpler one.

## Start

1. `alley` (POSIX sh) finds a python: `python3`, unless it is macOS's stub;
   else `kitty +launch`, kitty's built-in one, from `PATH` or where kitty's
   installer puts it. It follows symlinks to find its own folder.
2. `alley.py` resolves the target ([workspace.md](workspace.md)): a plain file
   becomes its repository plus the file to open. It writes a kitty session
   file, sets `ALLEY_DIR` (its folder), `ALLEY_SOCKET` and `ALLEY_AI`, and
   replaces itself with kitty, maximized: the user's own `kitty.conf`, then
   the repo's, named on its command line. kitty takes its
   icon from its config folder (`kitty.app.png`), so
   `KITTY_CONFIG_DIRECTORY` is Alley's `icon/` for it, and its `env` option
   hands the shells in it the user's own back (or none); a kitty run there is
   the user's. Files kitty would read from the user's folder by themselves
   (`open-actions.conf`, `launch-actions.conf`, kittens named alone) are not
   read in Alley's window. On Linux it gets the class `alley`, which
   `make install`'s desktop entry (`StartupWMClass`) gives the icon. exec keeps the pid, so kitty's socket,
   `/tmp/alley-<kitty pid>`, is known before kitty starts. Unless
   `ALLEY_DEBUG` is set, it first forks away from the shell, which gets its
   prompt back, with kitty's log sent nowhere.
3. The session opens two panes: the editor pane, and one AI pane beside it.
   Each runs in a loop, so nothing in it ends for good.
4. The editor pane (`alley --editor`) measures its cell in pixels, forks off
   the session's keeper (`manage`), and becomes Alley's nvim, whose tree
   opens in it. The keeper adds a terminal under the editor (or the
   session's terminals), AI panes up to `AI_PANES` (one) or the session's,
   opens its files, and lays every pane out. A session file cannot say beside which window a pane goes
   (`--next-to` is not read there), so the panes after the first two come
   from the keeper.

The same script serves the session and the keys through commands starting
`--` (`alley --editor`, `--key`, `--layout`, `--open`, `--pick`, `--follow`), so no file
or folder name can be taken for one.

## Panes

Each pane carries a kitty user var `role`: `editor`, `ai` or `term`. Titles are no use,
as shells change them. A pane opened another way counts as a terminal.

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

- the split with the editor pane on its left side: the pane 40 columns
  (`TREE_COLS`), the tree alone; with a file showing, as much again as a
  column of AI panes, so the file and each column get the same
- a split with only terminals below: those 30% of its height (the editor's
  column; `FOLLOW_SHARE`)
- any other: by panes side by side (or one above another), so three AI panes
  get a third each

A split moves only by resizing a window inside it with no split of the same
direction between, and one resize step moves it by one cell plus a pixel of
the whole window, clamped to 10-90%. So the step is worked out from the cell
size the editor pane measured, and the panes land in one move, within half a
step of their ratio.

A new pane goes where its kind goes (`where`), not beside the focused one:
splitting a middle pane would make a split with no window directly inside,
which no resize can reach. A terminal goes under the last terminal, in the
editor's column. An AI pane is a column of its own while there are fewer
than `AI_COLUMNS` (three), then goes under the column with the fewest, the
leftmost first, so the AI panes fill rows; a new column goes only beside a
column of one pane, as kitty would split the pane beside it, not its
column. Each column's panes share its height (the split rule above).

Whether a file shows comes from nvim: it widens the pane itself before it
opens one beside the tree (`alley --layout wide`), and narrows it when the
last window for files closes (`alley --layout narrow`). Otherwise
`alley --layout` asks it (`alley_wide`, `editor/alley.lua`); a close or a new
pane keeps the pane as wide as it is (`is_wide`).

The keeper watches the panes' sizes. When they change and then stay 0.3 s
(in the midst of a change kitty's state can look like another layout), it lays
them out again, once, if the window itself changed (`window`, `same_window`:
its panes, or its size in cells, as another window size, another monitor or
the font's size makes it), not if only a split moved. A border dragged by
hand, or moved in kitty's resizing mode, so stays where it was put, and the
change its own layout makes is not answered: the plan works from sizes kitty
gives in whole cells, so where the window is not a whole number of cells
(macOS, maximized) a layout can land a step off its plan, and answering it
would call for another, and another. A layout of panes already in place
moves nothing, so Alley's own changes call for nothing more.

## One move per change

Each change and the resizes it calls for go to kitty in one message, which
kitty applies together, so the panes redraw once at their final sizes.

- **Open** (a pane): the resizes are planned for the split tree as it will be
  (`foresee_split`) and sent with the launch.
- **Close**: kitty takes a pane away only after its program has exited, 20 to
  45 ms on. The resizes are sent the moment that program exits, through
  windows that move the same split before and after the removal, so they land
  right either way (`settle`).

## Keys

In the editor pane the close keys and the finder's (ctrl+alt+p, ctrl+alt+f)
go straight to nvim: `kitty.conf` unmaps them there (`map --when-focus-on
var:role=editor`, no action), and nvim maps them itself, the close keys to
`alley_tab_close` (`editor/alley.lua`), which closes the file in front and
may ask about changes not saved. Nothing is started for them, so they act at
once.

Elsewhere `kitty.conf` maps the close and new-window keys to
`alley --key close|new`, run in the background; `key` reads the focus and
applies the rules: never the editor pane; never the last AI pane or terminal;
a new pane of the focused kind where it goes (an AI pane from an AI pane,
else a terminal). After a close, focus goes to the nearest pane of the same
kind, or the editor pane. The keys that move panes are off: moving the
leftmost AI pane back would swap it with the editor pane.

## Shells

Terminals and the shell an AI pane drops to run `alley --shell`, which starts
the user's `$SHELL`. bash gets `--rcfile shell/bashrc`; zsh gets `ZDOTDIR`
pointed at `shell/zsh`, whose files read the user's own (from
`ALLEY_ZDOTDIR`), hand `ZDOTDIR` and a `HISTFILE` macOS set from it back, and
set the prompt. The prompt reads the repository's name and branch through
variables on each prompt, so a folder name is shown, never run. Other shells
start as they are.

## The editor

The editor pane runs Alley's own nvim, listening on
`/tmp/alley-<kitty pid>.nvim`, where Alley hands it files. It is started with
`-u editor/init.lua` and `NVIM_APPNAME=alley-nvim`, so neither the user's nvim
config nor the plugins, history and state kept beside it come in, and
Alley's nvim is the same everywhere. It is the only editor: without it
there is no tree, so `open_alley` refuses to start without nvim 0.12 or
later (`NVIM_MIN`).

Alley's nvim is the `nvim` on `PATH` if 0.12 or later, else the release
`make install` keeps in `~/.local/share/alley/nvim` (`alleys_nvim`), as its
plugins need it: mini.nvim, nvim-lspconfig and nvim-tree, at fixed releases,
cloned into its own pack folder
(`~/.local/share/alley-nvim/site/pack/alley/start`), where nvim loads them
without a plugin manager. `editor/init.lua` sets the line numbers, one status
line, no swap files (files are saved by hand and changed on disk by the AI
panes too; another nvim with one open is no warning), sources
`editor/alley.vim`, Alley's colour scheme (exact colours, `termguicolors`: the
terminal's yellow, which nvim's older scheme gives keywords, Alley's theme
makes near white), sets up mini.pick for the finder and the search, mini.diff
(a buffer's hunks against the git index, on its line numbers) and mini.git
(`:Git`), with keys after space g that mini.clue lists in a menu when space
is pressed, and runs `editor/alley.lua`.

`editor/alley.lua`:

- **The tree** is nvim-tree, in nvim's folder, which the editor pane starts
  nvim in: the target's, or for a workspace a folder of its own
  (`workspace_tree`), named as the workspace and made afresh under Alley's
  state (`$XDG_STATE_HOME/alley/workspaces/`) with a link to each folder it
  lists, by its name. nvim-tree opens links to folders as folders; they are
  drawn as folders, and a file opened through one opens under its own path
  (`alley_edit`), for git, the language servers and the tabs. Its icons
  come from mini.icons (in place of
  nvim-web-devicons), what the tree hides as Alley's: dot-files, `.git`,
  `__pycache__`, `node_modules`, `.venv`, `.mypy_cache`, `.pytest_cache`.
  What git ignores is shown, faint, not hidden: nvim-tree learns a
  repository's ignores only once it looks inside, so a folder would vanish
  just after a file is made in it. Lines join each entry to its folder. Names are
  coloured by git (`highlight_git`), git's letter at the right, in
  `editor/alley.vim`'s colours; a repository's own folder, which nvim-tree
  leaves uncoloured, by a decorator of Alley's (`Repository`), from
  `git status --porcelain` run in the background (`--no-optional-locks`)
  when it first shows and every 5 seconds, the tree drawn again when an
  answer changes. It follows the file in front. Started on nothing, as in the editor pane, it is nvim's one
  window; started on files, it opens beside them. With nvim-tree not
  installed (Alley updated, `make install` not run again), the pane says so.
- **The terminal follows the tree** (`follow`): 0.25 s after the cursor
  stops in the tree, to the top of the repository holding the selection
  (the nearest `.git` above it, no higher than the workspace's folder it is
  in, from `ALLEY_FOLDERS`; a workspace's own name goes nowhere), else its
  folder, unless that is the last folder sent. nvim runs `alley --follow`
  in the background, which types into the first terminal (kitty's
  `send-text`) only while its foreground process is the shell itself, at
  its prompt (kitty's `ls`), and says so (exit 1) otherwise, for the next
  move to try again: ctrl-e, space, ctrl-u (bash rings at ctrl-u on an empty
  line), ` cd -- '<folder>'` and ctrl-l. The leading space keeps the cd out
  of the shell's history, ctrl-l clears the screen.
- **No "Press ENTER"**: nvim moves on from a message longer than the room
  for it (`messagesopt` with `wait:0`), such as nvim-tree's question with a
  whole path in it in the narrow pane, and nvim-tree says only what went
  wrong (`notify` threshold `WARN`); `:messages` keeps them all.
- **Opening a file** goes through `alley_edit`, whoever opens it: the tree
  (a click, which leaves the cursor in the tree to go on there; Enter, `o`
  or a double click, which go to the file), the finder and the search, Alley itself (`open_file`,
  by `--remote-expr`). It opens in a window for files, never the tree's: with
  none, it widens the pane first, waits for nvim to see it wider, and opens
  one beside the tree (`botright vnew`), the tree kept at its width.
- **An image** opens as a file does (`BufReadCmd`), drawn by kitty with
  Unicode placeholders: `kitten icat --unicode-placeholder`, told the
  window's size in cells and pixels (the cell from `measure_cell`, in
  `ALLEY_CELL`), gives the image and the cells that show it, a character
  each, coloured with the image's id. nvim hands the image on to kitty
  (`nvim_ui_send`, nvim 0.12) and puts the cells in the buffer, coloured so
  (an extmark), so kitty draws the image wherever nvim draws them: it hides
  with its tab, comes back with it, and never covers the tree or a floating
  picker. A window of another size draws it again, fitted (`WinResized`);
  closing it lets kitty drop the image.
- **The tabs** are mini.tabline's, the listed buffers, a click going to one,
  with `●` added to the label of one with changes not saved; its colours
  link to the standard `TabLine` groups, which `editor/alley.vim` sets.
  Closing one (`alley_tab_close`, the close key) shows another
  open file in its window first, so the window stays; the last one closed,
  the pane narrows first and its window goes before nvim takes in the new
  size, so nvim draws the tree once, narrow. Opening the first draws the new
  window before the file loads, as a file's first load (its language's
  support, its server) can take a while.
- **The language servers** are nvim-lspconfig's settings, each enabled
  (`vim.lsp.enable`) where its program is installed; Python's,
  `jedi-language-server` from `PATH` or Alley's environment, is set there
  too, so it serves without nvim-lspconfig, with the project's `.venv`,
  `venv` or `$VIRTUAL_ENV` for jedi to read (`before_init`). On attach of one
  that goes to definitions, `gd` calls `vim.lsp.buf.definition`; ctrl+click
  is nvim's own tag jump, which goes through the server (nvim sets
  `tagfunc` to `vim.lsp.tagfunc`); the jump list (ctrl+o) is nvim's own. With
  `mousemoveevent` on, the terminal reports the mouse moving and whether
  ctrl is held: on `<C-MouseMove>` the name under the mouse is asked about
  (`textDocument/definition`, async) and underlined (`Underlined`, an
  extmark) if it has a definition; `<MouseMove>` takes the underline away.

## The finder, the search

ctrl+alt+p and ctrl+alt+f call `alley_pick` (`editor/init.lua`) in the
target's folder, or for a workspace the folder holding all it lists
(`workspace_root`, which `run_editor` hands nvim in `ALLEY_ROOT`). In the
editor nvim maps them itself; from another pane they run
`alley --pick find|search` in the background, which types the call into nvim
(`--remote-send`) and focuses the editor pane. The workspace's folders are first taken as the disk has them
(`true_path`: links followed, and on macOS each name in its own case, from
`F_GETPATH`), so one folder written two ways does not put the folder holding
them higher. In a workspace of several folders, with `rg`, they keep to its
folders (in `ALLEY_FOLDERS`): `rg --files` over them, the search given them
as globs; not through the tree's links, as mini.pick's `rg` does not follow
links. `alley_pick` opens mini.pick's files or text picker, floating in nvim.
The search is mini.pick's live one with `rg` or in a git repository, which it
needs; elsewhere, its plain one. What is picked opens through `alley_edit`.

## Sessions

The keeper saves the session every `SAVE_EVERY` seconds: from kitty's `ls`
the AI panes' and terminals' folders (their foreground program's) and the
AI panes' conversation ids, names and columns (`ai_columns`, left to right),
and from nvim, asked through its socket, the files
it has listed, the current one first. A window can close at any moment, so
there is no save on closing; the file is written whole (to a temporary name,
then renamed), and nothing is saved while the panes are coming or going, or
while nvim does not answer. It goes to
`$XDG_STATE_HOME/alley/<sha1 of the target>.json`, and the target to `last`,
which a bare `alley` opens.

Reopening, `open_alley` starts the first AI pane in its saved folder; the
keeper adds the terminals and the other AI panes where they go and
opens the files, the first in front. With no AI pane saved, both take a
workspace's `ai` list instead (`opening`, `workspace_ai`). Panes with a
column open in an order that lets `where` place them (`arranged`): each
column's first before any column's second, as a new column can go only
beside a column of one pane; then `where` puts each in its column, under
its last pane, or beside the last column for a new one. A pane's name is
the kitty user var `name` and its title (`launch --title`, or
`window_title` through remote control), which kitty keeps over the one its
program sets. Each AI pane has a conversation id, the
kitty user var `sid`, run by `alley --ai SID`. For claude that is
`--session-id SID` the first time and `--resume SID` once claude has a
transcript of it (`~/.claude/projects/*/SID.jsonl`, or under
`CLAUDE_CONFIG_DIR`): `--resume` of an id it lacks would open its picker.
`--continue` would not do: two panes in one folder would resume the same
conversation.

## Limits

- In kitty's stack layout (ctrl+shift+z) nothing is resized.
- The sizes and counts are constants at the top of `alley.py`: `TREE_COLS`
  (`ALLEY_TREE_WIDTH`, which nvim reads too),
  `AI_PANES`, `AI_COLUMNS`, `FOLLOW_SHARE`; what the tree hides, in
  `editor/alley.lua`.
- A workspace of several folders: without `rg`, the finder and the search
  take in all of the folder holding them, not only those.
