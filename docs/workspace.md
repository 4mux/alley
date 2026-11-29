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
  "settings": {},
  // Alley's own, optional: the AI panes it opens the first time
  "ai": [
    { "name": "Lead", "resume": "0b5f2a64-3c1d-4e8a-9f27-6d1c0e9a4b13" },
    { "name": "Tools", "column": 2 },
  ]
}
```

- **`folders`** and **`ai`** are the only keys read. Anything else
  (`settings`, `extensions`, ...) is ignored.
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
- **`ai`**, if there, is the AI panes the workspace opens the first time
  (while it has no session saved), one for each entry, in the first folder,
  laid out as any (three side by side, then rows under them) unless they
  say their columns. An entry's
  **`name`** is the pane's title (kitty's; the window shows the focused
  pane's); **`resume`** is the id of a claude conversation the pane carries
  on (`claude --resume`), and without it, or with an id not a claude one or
  given twice, the pane starts a conversation of its own. **`column`** (1,
  2, ...: only their order counts) puts the pane in that column, under
  those before it there; the columns share the width equally, the panes in
  one its height. An entry without one goes where a new pane goes. After
  that the session keeps the panes, their names, conversations and columns,
  as it keeps any
  ([usage.md](usage.md#sessions)): a change to `ai` shows only once the
  session file is deleted. Without `ai`, one AI pane.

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
