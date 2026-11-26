# Alley

Alley (Alley Kitty) is an IDE made of [kitty](https://sw.kovidgoyal.net/kitty/) panes:

- on the left, at full height, a tree of the workspace: a folder, or the folders a
  VS Code style `.json` lists (`folders`: `name`, `path`)
- on the right, AI panes side by side (claude by default) over a terminal that
  follows the tree to the top of the repo you are in
- a file clicked in the tree opens in nvim in a panel beside it; the other panes
  make room, and take it back when nvim quits

## Run

    make run                    # the folder you are in
    make run WS=~/work.json     # a workspace file
    make run WS=~/code          # another folder
    make run AI=bash            # shells in place of claude

Needs kitty, python3 (standard library only) and nvim. Linux and macOS.

## Keys

| key | does |
|---|---|
| click / Enter in the tree | open a folder, or a file in the nvim panel |
| ctrl+shift+enter | another pane of the focused kind beside it (claude by claude, else a terminal) |
| ctrl+w, ctrl+shift+w | close the focused pane; never the tree, the last claude pane or the last terminal |
| ctrl+shift+z | one pane full screen and back |
| ctrl+shift+0, `L` in the tree | every pane back to its size |
| `.` `r` in the tree | hidden files; look again |

Files git ignores are drawn faint. The panes' moving keys are off: moving a pane
would break the arrangement.

## How

`alley` writes a kitty session and starts kitty with `kitty.conf` laid over your
own. `alley.py` is the tree and the glue: it talks to kitty's remote-control
socket directly, reads the split structure kitty reports, works out each split's
ratio, and sends every change with its resizes in one message, so panes move once.
