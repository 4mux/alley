# Alley

Alley (Alley Kitty) is an IDE made of [kitty](https://sw.kovidgoyal.net/kitty/) panes:

- on the left, at full height, a tree of the workspace: a folder, or the folders a
  VS Code style `.json` lists (`folders`: `name`, `path`)
- on the right, AI panes side by side (claude by default) over a terminal that
  follows the tree to the top of the repo you are in
- a file clicked in the tree opens in an editor panel beside it; the other panes
  make room, and take it back when the editor quits

## Run

    ./alley                     # the folder you are in
    ./alley ~/work.json         # a workspace file
    ./alley ~/code              # another folder
    ALLEY_AI=bash ./alley       # shells in place of claude

Linux and macOS. Needs only kitty: Alley runs on any python 3, kitty's own
built-in one included, using nothing but the standard library, and draws its
tree with plain terminal codes. What it uses when it is there:

| | when present | otherwise |
|---|---|---|
| `python3` | runs Alley (starts a little quicker) | kitty's built-in python |
| editor | `ALLEY_EDITOR`, else `nvim`, else `vim` | `vi`, on every system |
| `git` | files it ignores drawn faint | nothing drawn faint |
| AI | `ALLEY_AI` (default `claude`) | the pane drops to a shell |

## Keys

| key | does |
|---|---|
| click / Enter in the tree | open a folder, or a file in the editor panel |
| ctrl+shift+enter | another pane of the focused kind (claude by claude, else a terminal) |
| ctrl+w, ctrl+shift+w | close the focused pane; never the tree, the last claude pane or the last terminal |
| ctrl+shift+z | one pane full screen and back |
| ctrl+shift+0, `L` in the tree | every pane back to its size |
| `.` `r` in the tree | hidden files; look again |

The panes' moving keys are off: moving a pane would break the arrangement.

## How

`alley` finds a python and runs `alley.py`, which writes a kitty session and
becomes kitty, with `kitty.conf` laid over your own. In the panes it is the tree
and the glue: it talks to kitty's remote-control socket directly, reads the
split structure kitty reports, works out each split's ratio, and sends every
change with its resizes in one message, so panes move once.
