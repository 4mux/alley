# How Alley works

All of it is in `alley.py`, run through the launcher `alley`, and the editor's
part in `editor/`. It needs kitty 0.42 or later (`KITTY_MIN`), the oldest it
is made and tested on; `open_alley` refuses an older one. Much of it was written against kitty 0.32:
where these notes name 0.32, the way taken then still works, and a newer
kitty may allow a simpler one.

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

When the window itself changes size, kitty scales every split by its ratio,
so the tree is no longer 34 columns. The tree pane is told (`SIGWINCH`); 0.3 s
later, once the panes have settled (in the midst of a pane opening kitty's
state can look like another window), it lays the panes out again if the window
changed (`resized`): the tree's height or the cell differ from the last
layout's, or kitty has scaled the tree off its 34 columns. Alley's own
changes leave the tree 34 columns and the window as it was, so they call for
nothing more. (The sum of the panes' widths would not tell: it moves with
their borders as panes open and close.)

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
AI pane or terminal; in the editor panel, when nvim listens there, the file
in front, by `alley_tab_close` typed in through `--remote-send` (typed, so
nvim may ask about changes not saved; the last file quits nvim, and the panel
goes as any editor that quits); a new pane after the last of its kind. After a close,
focus goes to the nearest pane of the same kind, or the tree after the editor
panel; kitty's own choice can be the tree, where the next close does nothing.
The keys that move panes are off: moving the leftmost AI pane back would swap
it with the tree, and 0.32 has no way to bar that for one pane only.

## The tree

Drawn with plain terminal codes, not curses, which not every python has. Each
frame is written whole between kitty's synchronized-update marks, and only when
it changed. Folders are read again every 2 seconds while idle. Which names git
ignores is asked once per folder and again when the folder changes.

Icons are Nerd Font glyphs, a folder's in its row's colour and a file's in its
type's, found by its name, then its extension. kitty has the Nerd Font symbols
built in (0.36 and later), so they show whatever the user's own font. A
repository has a folder's icon, its own colour, and no branch: the terminal's
prompt shows that.

What git sees changed comes from `git status --porcelain` in a thread
(`GitWatch`), so a slow repository never holds the tree up: at the start, on
`r`, and every 5 seconds while idle, for the tree's own folders and each
repository listed in it, each limited to that folder (`-- .`). It runs with
`--no-optional-locks`, so it never takes the index from a git the user is
running. Its result is swapped in whole, and the next frame shows it.

The terminal follows the selection 0.25 s after it stops moving, only when its
foreground process is a shell, by typing end, space, ctrl-u (bash rings at
ctrl-u on an empty line), ` cd -- '<folder>'` and ctrl-l, which clears the
screen. The leading space keeps the cd out of bash's history.

## Terminals

Terminals and the shell an AI pane drops to run `alley --shell`, which starts
the user's `$SHELL`. bash gets `--rcfile shell/bashrc`; zsh gets `ZDOTDIR`
pointed at `shell/zsh`, whose files read the user's own (from
`ALLEY_ZDOTDIR`), hand `ZDOTDIR` and a `HISTFILE` macOS set from it back, and
set the prompt. The prompt reads the repository's name and branch through
variables on each prompt, so a folder name is shown, never run. Other shells
start as they are.

## The editor panel

nvim is started listening on `/tmp/alley-<kitty pid>.nvim`, and later files
are handed to it there. It is Alley's own nvim: started with `-u
editor/init.lua` and `NVIM_APPNAME=alley-nvim`, so neither the user's nvim
config nor the plugins, history and state kept beside it come in, and
Alley's nvim is the same everywhere. `ALLEY_EDITOR`, when set, is run as it
is (nvim given only `--listen`). vim keeps the user's vimrc: it gets `--cmd
'set number'`, which runs before it, and after it `editor/alley.vim` unless
it set `g:colors_name`. vim and vi get later files as `:e <file>` typed in,
with what vi would expand escaped.

Alley's nvim is the `nvim` on `PATH` if 0.11.3 or later, else the release
`make install` keeps in `~/.local/share/alley/nvim` (`alleys_nvim`), as its
plugins need it: mini.nvim and nvim-lspconfig, at fixed releases, cloned into
its own pack folder (`~/.local/share/alley-nvim/site/pack/alley/start`),
where nvim loads them without a plugin manager. `editor/init.lua` sets the
line numbers, sources `editor/alley.vim`, Alley's colour scheme (exact
colours, `termguicolors`: the terminal's yellow, which nvim's older scheme
gives keywords, Alley's theme makes near white), sets up mini.pick for the
finder and the search, and runs `editor/alley.lua`.

`editor/alley.lua`: on `BufEnter` of a file other than the last, it runs
`alley --reveal FILE`, which types the tree's own escape into it; a file
outside the workspace selects nothing. The tabs are nvim's own tab line
(`showtabline=2`, `tabline=%!v:lua...`) drawing the listed buffers, with
click regions (`%N@v:lua.fn@`) that go to a buffer or close it (`confirm
bdelete`; the last, `confirm quit`), coloured by the standard `TabLine`
groups, which `editor/alley.vim` sets. The language servers are
nvim-lspconfig's settings, each enabled (`vim.lsp.enable`) where its program
is installed; Python's, `jedi-language-server` from `PATH` or Alley's
environment, is set there too, so it serves without nvim-lspconfig, with the
project's `.venv`, `venv` or `$VIRTUAL_ENV` for jedi to read (`before_init`).
On attach of one that goes to definitions, ctrl+click and `gd` call
`vim.lsp.buf.definition`; the jump list (ctrl+o) is nvim's own. With
`mousemoveevent` on, the terminal reports the mouse moving and whether ctrl
is held: on `<C-MouseMove>` the name under the mouse is asked about
(`textDocument/definition`, async) and underlined (`Underlined`, an extmark)
if it has a definition; `<MouseMove>` takes the underline away.

## The finder, the search

ctrl+alt+p and ctrl+alt+f run `alley --pick find|search` in the background.
With the editor panel open, it types into its nvim (`--remote-send`) a call
of `alley_pick` (`editor/init.lua`), and focuses the panel; closed, it opens
the panel, its nvim given that call to make at once (`alley --viewer --pick`).
`alley_pick` opens mini.pick's files or text picker, floating in nvim, in the
workspace's folder (`ALLEY_TARGET`, which `open_alley` sets for kitty and so
for every launch). The search is mini.pick's live one with `rg` or in a git
repository, which it needs; elsewhere, its plain one. A file picked opens in
nvim as any other, so the tab and the tree follow.

## Sessions

The tree saves the session every `SAVE_EVERY` seconds while idle, in a thread,
from the first interval after the panes are up: its own state, and from
kitty's `ls` the AI panes' and terminals' folders (their foreground
program's) and the AI panes' conversation ids, and from nvim, asked through
its socket, the files it has listed, the current one first. A window can
close at any moment, so there is no save on closing; the file is written
whole (to a temporary name, then renamed), and nothing is saved while the
panes are coming or going. It goes to `$XDG_STATE_HOME/alley/<sha1 of the
target>.json`, and the target to `last`, which a bare `alley` opens.

Reopening, `open_alley` starts the first AI pane and terminal in their saved
folders; the tree restores itself, `build` adds the other panes beside the
newest of their kind, and the editor panel opens with all the files
(`alley --viewer FILE...`). Each AI pane has a conversation id, the kitty
user var `sid`, run by `alley --ai SID`. For claude that is `--session-id SID`
the first time and `--resume SID` once claude has a transcript of it
(`~/.claude/projects/*/SID.jsonl`, or under `CLAUDE_CONFIG_DIR`): `--resume`
of an id it lacks would open its picker. `--continue` would not do: two
panes in one folder would resume the same conversation.

Opening the editor panel makes its room before it opens: a resize through
the tree moves the window's main split while the tree is still a pane of
it. Once the panel is beside the tree, with the AI row and the terminals' row
both split, no pane could move that split. `plan` reports where each split it
moves lands, so the plan after the panel opens starts from there.

## Limits

- In kitty's stack layout (ctrl+shift+z) nothing is resized.
- The sizes and counts are constants at the top of `alley.py`: `TREE_COLS`,
  `VIEWER_SHARE`, `FOLLOW_SHARE`, `AI_PANES`; the hidden names, `HIDE`.
