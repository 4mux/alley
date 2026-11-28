# What Alley opens

`alley TARGET` takes a folder, a workspace file or any other file. With no
TARGET it opens the session open last, or, the first time, the current folder;
a TARGET that does not exist stops it with
`alley: <path>: no such file or folder`. Each reopens as it was left
([usage.md](usage.md#sessions)); what follows is what it opens the first time.

Whichever it is, the window holds the same things: the editor, its tree
showing where TARGET is and a terminal under it; an AI pane.

| TARGET | the tree shows | the panes start in |
|---|---|---|
| a folder | its contents | the folder |
| a workspace file | its name, and under it the folders it lists | the first of them |
| any other file | its repository, the file open beside the tree (an image too, drawn by kitty) | the repository |

## A folder

The tree shows the folder's contents under the folder's name.

## Any other file

The tree shows the top of the git repository holding the file: the nearest
folder above it with a `.git` (a folder, or a file in a git worktree). Outside
any repository, the file's own folder. The file opens beside the tree, and
the tree follows it to it.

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
  ...) is ignored.
- **`path`** is relative to the file's own folder. `~` is the home folder; an
  absolute path is used as it is.
- An entry without a string `path` (VS Code's remote `uri` entries, for one)
  is skipped.
- **`name`** is the folder's name in the tree; without it, the folder's
  own. Two of a name get numbered.
- The tree shows the workspace's name (the file's, without its extension)
  and under it its folders, nothing above or beside them; the finder and the
  search keep to them. The panes start in the first; with none, in the
  file's folder.
- A folder written two ways (through a link, or on macOS in another case,
  `Projects` for `projects`) is the same folder.

Beyond JSON, two things VS Code allows:

- Comments on lines of their own: `// ...`. A `//` after a value on the same
  line, and `/* ... */` blocks, are not understood; with either, the file is not
  JSON, so it opens as a file.
- A trailing comma before `}` or `]`. This is done by text, so it applies inside
  strings too: `"a,}"` reads as `"a}"`.

## What the tree hides

`.git`, `__pycache__`, `node_modules`, `.venv`, `.mypy_cache`,
`.pytest_cache` and dot-files (`H` in the tree shows those). What git ignores
is shown, faint.
