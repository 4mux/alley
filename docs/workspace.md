# What Alley opens

`alley TARGET` takes a folder, a workspace file or any other file. With no
TARGET it opens the session open last, or, the first time, the current folder;
a TARGET that does not exist stops it with
`alley: <path>: no such file or folder`. Each reopens as it was left
([usage.md](usage.md#sessions)); what follows is what it opens the first time.

Whichever it is, the window holds the same three things: the tree, showing
where TARGET is; an AI pane; a terminal.

| TARGET | the tree shows | the panes start in |
|---|---|---|
| a folder | its contents | the folder |
| a workspace file | the folders it lists | the first of them |
| any other file | its repository, the file selected and open in the editor panel (an image, shown) | the repository |

## A folder

The tree shows the folder's contents under the folder's name.

## Any other file

The tree shows the top of the git repository holding the file: the nearest
folder above it with a `.git` (a folder, or a file in a git worktree). Outside
any repository, the file's own folder. The folders down to the file are
opened, the file selected, and the file opened in the editor panel.

## A workspace file

A file is a workspace file when its content is a JSON object with a `folders`
list, whatever its name or extension. `package.json` is not one, so it opens as
a file. The format is VS Code's:

```jsonc
{
  // one line per folder
  "folders": [
    { "name": "Game", "path": "game" },
    { "path": "~/code/tools" },
  ],
  "settings": {}
}
```

- **`folders`** is the only key read. Anything else (`settings`, `extensions`,
  ...) is ignored. An empty list gives an empty tree.
- **`path`** is relative to the file's own folder. `~` is the home folder; an
  absolute path is used as it is.
- **`name`** is what the tree shows. Without it, the folder's own name.
- An entry without a string `path` (VS Code's remote `uri` entries, for one)
  is skipped.
- A `path` that does not exist is listed, drawn faint, and does nothing.
- The folders appear in the file's order, collapsed. With none, the panes start
  in the file's folder.
- The tree's title is the file's name without its extension.

Beyond JSON, two things VS Code allows:

- Comments on lines of their own: `// ...`. A `//` after a value on the same
  line, and `/* ... */` blocks, are not understood; with either, the file is not
  JSON, so it opens as a file.
- A trailing comma before `}` or `]`. This is done by text, so it applies inside
  strings too: `"a,}"` reads as `"a}"`.

## What the tree hides

A folder that holds git repositories without being one, like `~/code`, shows
only folders at its top: loose files there are clutter. Everywhere else, all
but `.git`, `__pycache__`, `node_modules`, `.venv`,
`.mypy_cache`, `.pytest_cache` and dot-files (`.` in the tree shows those).
Files that git ignores are drawn faint, when git is installed.

## Where the terminal goes

The bottom terminal follows the tree's selection to the top of the git
repository holding it, looking no higher than the workspace folder it is in.
Outside any repository, it goes to the selected folder, or a selected file's
folder. Each move clears the terminal's screen, and the `cd` stays out of the
shell's history: in bash with `HISTCONTROL` holding `ignorespace` (Ubuntu's
default `ignoreboth` does), in zsh with `setopt HIST_IGNORE_SPACE`.
