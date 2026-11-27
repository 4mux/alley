# How Alley works

Alley is one kitty window running Alley's own nvim, and every pane is one of
nvim's windows. `alley.py`, run through the launcher `alley`, opens it and
serves it a few commands; `editor/` is the nvim part. It needs kitty 0.42 or
later (`KITTY_MIN`) and nvim 0.12 or later (`NVIM_MIN`); `open_alley`
refuses older ones, and `make install` gets both.

## Start

1. `alley` (POSIX sh) finds a python: `python3`, unless it is macOS's stub;
   else `kitty +launch`, kitty's built-in one, from `PATH` or where kitty's
   installer puts it. It follows symlinks to find its own folder.
2. `alley.py` resolves the target ([workspace.md](workspace.md)): a plain file
   becomes its repository plus the file to open. It sets `ALLEY_DIR` (its
   folder), `ALLEY_TARGET`, `ALLEY_AI` and `ALLEY_NVIM` (nvim's socket,
   `/tmp/alley-<kitty pid>.nvim`: exec keeps the pid, so it is known before
   kitty starts), and replaces itself with kitty, maximized, its one window
   running `alley --editor` in a loop: the user's own `kitty.conf`, then the
   repo's, named on its command line. Unless `ALLEY_DEBUG` is set, it first
   forks away from the shell, which gets its prompt back, with kitty's log
   sent nowhere.
3. kitty takes its icon from its config folder (`kitty.app.png`, and
   `kitty.app-128.png` for X11), so `KITTY_CONFIG_DIRECTORY` is Alley's
   `icon/` for it, and its `env` option hands the programs in it the user's
   own back (or none); a kitty run there is the user's. Files kitty would read
   from the user's folder by themselves (`open-actions.conf`,
   `launch-actions.conf`, kittens named alone) are not read in Alley's window.
   On Linux it gets the class `alley`, which `make install`'s desktop entry
   (`StartupWMClass`) gives the icon.
4. `alley --editor` (`run_editor`) becomes Alley's nvim, in the tree's folder,
   with `-u editor/init.lua` and `NVIM_APPNAME=alley-nvim`, so neither the
   user's nvim config nor the plugins, history and state kept beside it come
   in. It hands nvim the session to bring back (`ALLEY_RESTORE`, from
   `load_session`), where to save it (`ALLEY_SESSION`), the cell's size in
   pixels for images (`ALLEY_CELL`), kitty's `kitten` (`ALLEY_KITTEN`), where
   the panes start (`ALLEY_HOME`) and the workspace's folders
   (`ALLEY_FOLDERS`).
5. nvim opens the tree in its one window and lays the panes down from it
   (`open`, `editor/panes.lua`).

## The panes

`editor/panes.lua`. Each window is of a kind (`kind`): the tree (nvim-tree's,
by its filetype), the terminal under it and the AI panes (the window
variable `alley`), a floating one (a picker), else a window for files.

- **Laid down** (`open`): the terminal under the tree (`belowright split`),
  then the AI panes the session had, or `AI_PANES` (one), and its files, the
  first in front.
- **A new AI pane** (`ai`, `ai_window`) is a column of its own on the right
  (`botright vnew`) while there are fewer than `AI_COLUMNS` (three), then goes
  under the column with the fewest (`belowright new`), the leftmost first, so
  the AI panes fill rows. Its columns are read from the windows' positions.
- **Sizes** (`layout`, on any change and `VimResized`): `wincmd =`, so the
  window for files and each column of AI panes are alike in width and a
  column's AI panes alike in height; then the tree its width
  (`ALLEY_TREE_WIDTH`) and its terminal its share of the height
  (`TERM_SHARE`), which `winfixheight` keeps through the next `wincmd =`.
- **A terminal** (`run`): nvim's own (`jobstart` with `term`), in an
  unlisted buffer (no tab), no line numbers; entering its window starts
  typing to it (`startinsert`). The empty buffer a new window gets goes.
- **An AI pane** runs `while :; do alley --ai SID; alley --shell; done` in
  its folder, so `exit` never closes it; its folder and conversation id are
  window variables (`alley_cwd`, `alley_sid`).
- **The window for files** shows only while a file is open: the first to
  open makes it, full height between the tree's column and the AI panes
  (`files_window`); the last to close takes it away (`alley_tab_close`).
  nvim splits a window, never a column, so to make it the terminal under the
  tree steps out of its window (its shell runs on, its buffer kept), the
  tree's window is split (`rightbelow vnew`), and the terminal comes back
  under the tree, all in one go, before nvim draws. A terminal's restart on
  exit finds the window showing it then, as that window can change.
- **Typing into a terminal** starts when its window is entered, decided once
  Alley's own moves between windows are done (`vim.schedule`): they pass
  through terminals, and insert mode would otherwise carry over to the
  window they end in.

## The AI panes' conversations

`alley --ai SID` runs `ALLEY_AI`. For claude that is `--session-id SID` the
first time and `--resume SID` once claude has a transcript of it
(`~/.claude/projects/*/SID.jsonl`, or under `CLAUDE_CONFIG_DIR`):
`--resume` of an id it lacks would open its picker. `--continue` would not
do: two panes in one folder would resume the same conversation.

## Keys

The keys are nvim's own mappings, in every mode, a terminal's too, so
nothing comes between a key and what it does (`editor/panes.lua`). kitty
passes them on: it unmaps its own ctrl+shift+w and ctrl+shift+enter, and on
macOS turns cmd+w, shift+cmd+d and cmd+enter into ctrl+w and
ctrl+shift+enter (`send_key`), as terminals tell programs of no cmd key.
nvim tells kitty's keyboard protocol apart from older codes, so ctrl+shift
and ctrl+alt keys reach it as themselves. Close: the
AI pane in front (never the last; the focus to the one before it), or the
file in front (`alley_tab_close`, so nvim may ask about changes not saved);
nothing in the tree or its terminal. New: another AI pane, in the folder of
the one in front. Layout: `layout`. ctrl+alt+arrows go between windows from
any mode, a terminal's too.

## Shells

The terminal under the tree and the shell an AI pane drops to run
`alley --shell`, which starts the user's `$SHELL`. bash gets `--rcfile
shell/bashrc`; zsh gets `ZDOTDIR` pointed at `shell/zsh`, whose files read
the user's own (from `ALLEY_ZDOTDIR`), hand `ZDOTDIR` and a `HISTFILE` macOS
set from it back, and set the prompt. The prompt reads the repository's name
and branch through variables on each prompt, so a folder name is shown,
never run. Other shells start as they are.

## The editor

Alley's nvim is the `nvim` on `PATH` if 0.12 or later, else the release
`make install` keeps in `~/.local/share/alley/nvim` (`alleys_nvim`). Its
plugins, mini.nvim, nvim-lspconfig and nvim-tree, at fixed releases, are
cloned into its own pack folder (`~/.local/share/alley-nvim/site/pack/alley/start`),
where nvim loads them without a plugin manager. `editor/init.lua` sets the
line numbers, one status line, no swap files (files are saved by hand and
changed on disk by the AI panes too; another nvim with one open is no
warning), sources `editor/alley.vim`, Alley's colour scheme (exact colours,
`termguicolors`), sets up mini.pick for the finder and the search,
mini.diff (a buffer's hunks against the git index, on its line numbers) and
mini.git (`:Git`), with keys after space g that mini.clue lists in a menu
when space is pressed, and runs `editor/alley.lua`, which loads
`editor/panes.lua`.

`editor/alley.lua`:

- **The tree** is nvim-tree, in nvim's folder: the target's, or for a
  workspace a folder of its own (`workspace_tree`), named as the workspace
  and made afresh under Alley's state (`$XDG_STATE_HOME/alley/workspaces/`)
  with a link to each folder it lists, by its name. nvim-tree opens links to
  folders as folders; they are drawn as folders, and a file opened through
  one opens under its own path (`alley_edit`), for git, the language servers
  and the tabs. Its icons come from mini.icons (in place of
  nvim-web-devicons), what the tree hides as Alley's: dot-files, `.git`,
  `__pycache__`, `node_modules`, `.venv`, `.mypy_cache`, `.pytest_cache`;
  and what git ignores; lines join each entry to its folder, and no `~`
  fills its empty rows (set on nvim-tree's own open event, as it fills its
  window without autocommands). Names are coloured by git (`highlight_git`),
  git's letter at the right, in `editor/alley.vim`'s colours; a repository's
  own folder, which nvim-tree leaves uncoloured, by a decorator of Alley's
  (`Repository`), from `git status --porcelain` run in the background
  (`--no-optional-locks`) when it first shows and every 5 seconds, the tree
  drawn again when an answer changes. It follows the file in front. With
  nvim-tree not installed (Alley updated, `make install` not run again), its
  window says so, and the panes are laid down beside it all the same.
- **The terminal follows the tree** (`follow`): 0.25 s after the cursor
  stops in the tree, to the top of the repository holding the selection
  (the nearest `.git` above it, no higher than the workspace's folder it is
  in, from `ALLEY_FOLDERS`; a workspace's own name goes nowhere), else its
  folder; only when the shell has no process under it
  (`nvim_get_proc_children`) and the folder is not the last one sent. It
  types ctrl-e, space, ctrl-u (bash rings at ctrl-u on an empty line),
  ` cd -- '<folder>'` and ctrl-l: the leading space keeps the cd out of the
  shell's history, ctrl-l clears the screen.
- **Opening a file** goes through `alley_edit`, whoever opens it: the tree
  (one click, Enter), the finder and the search, Alley itself (`alley
  --open`, by `--remote-expr`). It opens in the window for files.
- **An image** opens as a file does (`BufReadCmd`), drawn by kitty with
  Unicode placeholders: `kitten icat --unicode-placeholder`, told the
  window's size in cells and pixels, gives the image and the cells that show
  it, a character each, coloured with the image's id. nvim hands the image on
  to kitty (`nvim_ui_send`) and puts the cells in the buffer, coloured so (an
  extmark), so kitty draws the image wherever nvim draws them: it hides with
  its tab, comes back with it, and never covers the tree or a floating
  picker. A window of another size draws it again, fitted (`WinResized`);
  closing it lets kitty drop the image.
- **The tabs** are nvim's own tab line (`showtabline=2`,
  `tabline=%!v:lua...`) drawing the listed buffers, with click regions
  (`%N@v:lua.fn@`) that go to a buffer or close it, coloured by the standard
  `TabLine` groups, which `editor/alley.vim` sets. Closing one shows another
  open file in its window; closing the last closes the window.
- **The language servers** are nvim-lspconfig's settings, each enabled
  (`vim.lsp.enable`) where its program is installed; Python's,
  `jedi-language-server` from `PATH` or Alley's environment, is set there
  too, so it serves without nvim-lspconfig, with the project's `.venv`,
  `venv` or `$VIRTUAL_ENV` for jedi to read (`before_init`). On attach of one
  that goes to definitions, ctrl+click and `gd` call
  `vim.lsp.buf.definition`; the jump list (ctrl+o) is nvim's own. With
  `mousemoveevent` on, the terminal reports the mouse moving and whether
  ctrl is held: on `<C-MouseMove>` the name under the mouse is asked about
  (`textDocument/definition`, async) and underlined (`Underlined`, an
  extmark) if it has a definition; `<MouseMove>` takes the underline away.

## The finder, the search

ctrl+alt+p and ctrl+alt+f call `alley_pick` (`editor/init.lua`) in the
target's folder, or for a workspace the folder holding all it lists
(`ALLEY_ROOT`, from `workspace_root`). The workspace's
folders are first taken as the disk has them (`true_path`: links followed,
and on macOS each name in its own case, from `F_GETPATH`), so one folder
written two ways does not put the folder holding them higher. In a workspace
of several folders, with `rg`, they keep to its folders (in
`ALLEY_FOLDERS`): `rg --files` over them, the search given them as globs; not
through the tree's links, as mini.pick's `rg` does not follow links.
`alley_pick` opens mini.pick's files or text picker, floating in nvim. The
search is mini.pick's live one with `rg` or in a git repository, which it
needs; elsewhere, its plain one. What is picked opens through `alley_edit`.

## Sessions

nvim saves the session every 5 seconds and on leaving (`save`,
`editor/panes.lua`): the AI panes' folders and conversation ids, column by
column, and the files it has listed, the one in front first. The file is
written whole (to a temporary name, then renamed), and nothing is saved
before the session has been brought back. It goes to
`$XDG_STATE_HOME/alley/<sha1 of the target>.json`, and the target to `last`,
which a bare `alley` opens. Reopening, `load_session` reads it back with
only what still exists (folders, files, well-formed ids), for nvim to lay
down.

## Limits

- The sizes and counts are constants at the top of `editor/panes.lua`
  (`TERM_SHARE`, `AI_PANES`, `AI_COLUMNS`), the tree's width from
  `ALLEY_TREE_WIDTH`; what the tree hides, in `editor/alley.lua`.
- An AI pane's folder is the one it started in: a `cd` in its shell is not
  saved.
