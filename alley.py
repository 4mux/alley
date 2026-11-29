#!/usr/bin/env python3
"""Alley (Alley Kitty): an IDE made of kitty panes. On the left the editor, Alley's
nvim with its tree, narrow until a file is open; AI panes on the right, over a
terminal. Needs only kitty: it runs on any python 3, kitty's own built-in one
included, with nothing but the standard library.

  alley [TARGET]         open Alley on TARGET: a folder, a workspace file, or
                         any other file (its repository, the file open), as
                         it was left; default the session open last, else
                         the current folder. docs/workspace.md

Its own commands, run by the session and kitty.conf:

  alley --editor TARGET [FILE] the editor pane (the left one): Alley's nvim with
                               its tree, and beside it the session's keeper
  alley --layout [wide|narrow] put every pane back to its size (the editor wide,
                               a file open; narrow, the tree alone; else asked)
  alley --shell                the user's shell with Alley's prompt
  alley --ai SID               ALLEY_AI, in the AI pane's conversation SID
  alley --open FILE            FILE in the editor (an image too: drawn by kitty)
  alley --pick find|search     the editor's picker: a file by name, a line holding a text
  alley --key close|new        close / new window: never the editor pane, never
                               the last AI pane or terminal
  alley --follow FOLDER        the terminal to FOLDER, while its shell is idle

Panes are known by the kitty user var `role` (editor, ai), not by
title, because shells retitle their windows.
"""
import copy
import fcntl
import glob
import hashlib
import json
import os
import re
import shlex
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import termios
import time
import uuid

_TREE = os.environ.get('ALLEY_TREE_WIDTH', '')
TREE_COLS = max(int(_TREE), 20) if _TREE.isdigit() else 40  # the tree's pane, alone, in cells
AI_PANES = 1            # AI panes at the start; ctrl+shift+enter adds more
AI_COLUMNS = 3          # AI panes side by side, full height; more go under them
FOLLOW_SHARE = 0.30     # the terminals' share of the height, under the editor
SAVE_EVERY = 5          # seconds between saves of the session
KITTY_MIN = (0, 42)     # the oldest kitty Alley is made and tested on
NVIM_MIN = (0, 12)      # the oldest nvim it is made for (editor/: the tree, images)
ME = os.path.abspath(__file__)
HERE = os.path.dirname(ME)


def me(*args):
    """A command running alley.py again, through the launcher `alley`, which
    finds a python (kitty's own when there is no other)."""
    return [os.path.join(HERE, 'alley'), *args]


# ---------------------------------------------------------------- kitty glue

def _socket_path():
    # panes get the socket in KITTY_LISTEN_ON; kitty's background launches
    # (the keys in kitty.conf) do not, but they inherit ALLEY_SOCKET, set by
    # open_alley before it became kitty; failing both, their parent is kitty
    # and kitty.conf names the socket by kitty's pid
    addr = (os.environ.get('KITTY_LISTEN_ON') or os.environ.get('ALLEY_SOCKET')
            or f'unix:/tmp/alley-{os.getppid()}')
    if not addr.startswith('unix:'):
        return None
    path = addr[5:]
    return '\0' + path[1:] if path.startswith('@') else path   # @: Linux abstract


def _frame(cmd, payload, answer=True):
    # an old version number: kitty refuses clients newer than itself
    msg = {'cmd': cmd, 'version': [0, 14, 2], 'payload': payload}
    if not answer:
        msg['no_response'] = True
    return b'\x1bP@kitty-cmd' + json.dumps(msg).encode() + b'\x1b\\'


def kc(cmd, **payload):
    """One remote-control command, straight down kitty's socket: what
    `kitten @` sends, without starting a program each time (~1 ms, not 65).
    Returns kitty's answer, {'ok': False, ...} on failure."""
    path = _socket_path()
    if not path:
        return {'ok': False, 'error': 'no kitty socket'}
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(3)
            s.connect(path)
            s.sendall(_frame(cmd, payload))
            buf = b''
            while not buf.endswith(b'\x1b\\'):
                chunk = s.recv(1 << 16)
                if not chunk:
                    break
                buf += chunk
        return json.loads(buf[len(b'\x1bP@kitty-cmd'):-2])
    except (OSError, ValueError) as e:
        return {'ok': False, 'error': str(e)}


def burst(cmds):
    """Several commands in one message, unanswered: kitty applies them in one
    go and the panes redraw once at their final sizes, never in steps."""
    path = _socket_path()
    if not path or not cmds:
        return
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(3)
            s.connect(path)
            s.sendall(b''.join(_frame(c, p, answer=False) for c, p in cmds))
    except OSError:
        pass


def kind(w):
    """A pane's kind, from the kitty user var `role`: editor, ai or term; a
    pane opened another way counts as a terminal."""
    return w.get('user_vars', {}).get('role') or 'term'


def tab_state():
    """The tab holding the editor pane: its windows by id, its split tree (kitty's
    layout_state, groups turned to window ids) and layout name; None if gone."""
    r = kc('ls')
    try:
        data = json.loads(r['data'])
    except (KeyError, TypeError, ValueError):
        if os.environ.get('ALLEY_DEBUG'):
            print('ls failed:', r, file=sys.stderr)
        return None
    for osw in data:
        for tab in osw['tabs']:
            wins = {w['id']: w for w in tab['windows']}
            if not any(kind(w) == 'editor' for w in wins.values()):
                continue
            g2w = {g['id']: g['windows'][0] for g in tab.get('groups', []) if g.get('windows')}

            ids = iter(range(1, 1 << 30))

            def conv(n):
                if isinstance(n, dict):
                    return {'pair': next(ids), 'h': n.get('horizontal', True),
                            'bias': n.get('bias', 0.5),
                            'one': conv(n.get('one')), 'two': conv(n.get('two'))}
                return g2w.get(n)
            pairs = conv((tab.get('layout_state') or {}).get('pairs'))
            cell = (8, 17)                  # until the editor pane has measured it
            for w in wins.values():
                if kind(w) == 'editor':
                    try:
                        cell = tuple(int(x) for x in w['user_vars']['cell'].split('x'))
                    except (KeyError, ValueError):
                        pass
            return {'wins': wins, 'pairs': pairs, 'layout': tab.get('layout'), 'cell': cell,
                    'platform_id': osw.get('platform_window_id')}
    return None


def find(st, k):
    """The panes of kind k, oldest first."""
    return sorted((w for w in st['wins'].values() if kind(w) == k), key=lambda w: w['id'])


SHELL_CMD = ' '.join(shlex.quote(x) for x in me('--shell'))
TERM_LOOP = f'while :; do {SHELL_CMD} || sleep 1; done'   # a terminal outlives exit
SHELLS = ('bash', 'zsh', 'fish', 'sh', 'dash', 'ksh', 'tcsh')


def ai_loop(sid):
    """An AI pane's command: the AI (alley --ai), a shell when it exits, the
    AI again when the shell exits; exit alone never closes the pane (alley
    --key does). sid is the pane's conversation."""
    return f"while :; do {' '.join(shlex.quote(x) for x in me('--ai', sid))}; {SHELL_CMD}; done"


def ai(sid):
    """Become ALLEY_AI, in the pane's conversation sid."""
    os.execv('/bin/sh', ['sh', '-c', ai_command(os.environ.get('ALLEY_AI', 'claude'), sid)])


def ai_command(cmd, sid):
    """cmd, the AI, held to the conversation sid when it is claude: started
    with --session-id, resumed with --resume once claude has it (its own
    transcripts say; --resume of one it lacks opens a picker). So a pane
    reopened, or its AI started again, carries on where it was, and no two
    panes share one. Any other AI runs as it is."""
    words = shlex.split(cmd)
    try:
        sid = str(uuid.UUID(sid))
    except (TypeError, ValueError):
        return cmd
    if not words or os.path.basename(words[0]) != 'claude':
        return cmd
    home = os.environ.get('CLAUDE_CONFIG_DIR') or os.path.expanduser('~/.claude')
    known = glob.glob(os.path.join(glob.escape(home), 'projects', '*', sid + '.jsonl'))
    return f"{cmd} {'--resume' if known else '--session-id'} {sid}"


def new_pane(k, place, cwd, sid=None, name=None):
    """kitty's launch of a pane of kind k, ai or term, in folder cwd, at
    place (where). An AI pane gets its conversation, sid or a new one, and
    its name, if it has one, for its title (kitty's: the program's own
    title does not replace it)."""
    if k == 'ai':
        sid = sid or str(uuid.uuid4())
        var, args = ['role=ai', f'sid={sid}'], ['sh', '-c', ai_loop(sid)]
    else:
        var, args = ['role=term'], ['sh', '-c', TERM_LOOP]
    beside, h = place
    launch = {'type': 'window', 'next_to': f'id:{beside}', 'location': 'vsplit' if h else 'hsplit',
              'cwd': cwd, 'var': var, 'args': args}
    if name:
        launch.update(var=var + [f'name={name}'], window_title=name)
    return launch


def where(st, k, column=None):
    """(window, side by side) where a new pane of kind k goes: a terminal
    under the last terminal, in the column under the editor (the first,
    under the editor itself); an AI pane in its column if it has one (from
    1, the left; one more than there are: a new one), else a column of its
    own while there are fewer than AI_COLUMNS, then under the column with the
    fewest, the leftmost first, so the AI panes fill rows. A new column goes
    only beside a column of one pane: beside a pane under another, it would
    split that pane, not the column (arranged opens each column's first pane
    before any second)."""
    if k == 'term':
        return [w for w in leaves(st['pairs']) if kind(st['wins'][w]) in ('editor', 'term')][-1], False
    cols = ai_columns(ai_area(st))
    if column:
        return (cols[column - 1][-1], False) if column <= len(cols) else (cols[-1][0], True)
    if len(cols) < AI_COLUMNS and len(cols[-1]) == 1:
        return cols[-1][0], True
    return min(cols, key=len)[-1], False


def ai_area(st):
    """The part of the split tree holding the AI panes and nothing else."""
    n = st['pairs']
    while not _leaf(n) and any(kind(st['wins'][w]) != 'ai' for w in leaves(n) if w in st['wins']):
        n = n['one'] if any(w in st['wins'] and kind(st['wins'][w]) == 'ai' for w in leaves(n['one'])) else n['two']
    return n


def ai_columns(n):
    """The AI panes' part of the split tree as columns, each its window ids
    top to bottom."""
    if _leaf(n):
        return [[n]]
    if n['h']:
        return ai_columns(n['one']) + ai_columns(n['two'])
    return [leaves(n)]


def shell():
    """The user's shell with Alley's prompt (shell/): bash and zsh read the
    user's own startup files first; any other shell runs as it is."""
    sh = os.environ.get('SHELL') or '/bin/sh'
    rc = os.path.join(HERE, 'shell')
    if os.path.basename(sh) == 'bash':
        os.execv(sh, [sh, '--rcfile', os.path.join(rc, 'bashrc'), '-i'])
    if os.path.basename(sh) == 'zsh':
        os.environ['ALLEY_ZDOTDIR'] = os.environ.get('ZDOTDIR') or os.path.expanduser('~')
        os.environ['ZDOTDIR'] = os.path.join(rc, 'zsh')
    os.execv(sh, [sh])


def build(root, saved):
    """The session lays down the editor beside an AI pane; the rest is added
    from here, each where it goes (where: a session file cannot say beside
    which window): AI panes up to AI_PANES or as many as were saved, and the
    terminals under the editor, one or as many as were saved, each in the
    folder, conversation, name and column it had."""
    st = tab_state()
    if not st or not find(st, 'ai'):
        return False
    want = {'ai': still_to_open(saved['ai'] + [{}] * (AI_PANES - len(saved['ai'])), find(st, 'ai')),
            'term': ([{'cwd': d} for d in saved['terms']] or [{}])[len(find(st, 'term')):]}
    for k in ('ai', 'term'):
        for p in want[k]:
            kc('launch', **new_pane(k, where(st, k, p.get('column')), p.get('cwd') or root,
                                    p.get('sid'), p.get('name')))
            st = tab_state()
    kc('focus-window', match='var:role=editor')
    return True


def still_to_open(panes, opened):
    """The AI panes of the session still to open, beside those opened (the
    first, open_alley's): by conversation, so that none opens twice and none
    is left out, even should the session have changed between open_alley's
    look and the keeper's; by count for those without one."""
    have = {w.get('user_vars', {}).get('sid') for w in opened}
    rest = [p for p in panes if p.get('sid') not in have]
    return rest if len(rest) < len(panes) else rest[len(opened):]


def layout(wide=None):
    """Every split to its ratio, in one burst; the editor pane wide (a file
    showing) or narrow (the tree alone), as nvim says when not told. Whether
    anything moved."""
    st = tab_state()
    if not st or not st['pairs'] or st['layout'] != 'splits':
        return False
    if wide is None:
        answer = nvim_remote('--remote-expr', 'v:lua.alley_wide()')
        if answer is None:                  # nvim busy, or not up yet: as it is
            return False
        wide = answer.strip() == '1'
    cmds = plan(st, wide=wide)
    burst(cmds)
    return bool(cmds)


def _leaf(n):
    return not isinstance(n, dict)


def _extent(st, n, h):
    """n's size in pixels along h (horizontal: width): cells times the cell,
    plus a pixel or two of border per pane."""
    cw, ch = st['cell']
    if n is None:
        return 0
    if _leaf(n):
        w = st['wins'].get(n)
        return (w['columns'] * cw if h else w['lines'] * ch) + 2 if w else 0
    a, b = _extent(st, n['one'], h), _extent(st, n['two'], h)
    return a + b if n['h'] == h else max(a, b)


def _moved_by(root, w, h):
    """The id of the split a resize of window w along h moves in tree root:
    its nearest enclosing split of that direction (kitty skips half-empty ones)."""
    def walk(n, inner):
        if n is None:
            return None
        if _leaf(n):
            return inner if n == w else None
        if n['h'] == h and n['one'] is not None and n['two'] is not None:
            inner = n['pair']
        return walk(n['one'], inner) or walk(n['two'], inner)
    return walk(root, None)


def plan(st, extent=None, also=None, wide=False):
    """The resizes that put every split at its ratio, whatever panes have
    been opened or closed. st may be foreseen (foresee_*); extent is then the
    window's (width, height) in pixels from before the change. With also (the
    state before a close), a resize goes only through a window that moves the
    same split in both, so it lands right whether or not kitty has taken the
    closed pane away yet. With wide, the editor pane has a file open.
      the editor pane TREE_COLS wide, or with a file open as much again as
      a column of AI panes, so the file and each column get the same;
      any other split shares by panes side by side (or one above another),
      so three AI panes get a third each, two a half.
    A split moves only by resizing a window inside it with no split of the
    same direction between. One resize step moves a split by (cell + 1 px)
    of the whole window, so the step is worked out exactly and the panes
    land in one move; kitty clamps splits to 0.1-0.9."""
    wins, root = st['wins'], st['pairs']
    cw, ch = st['cell']
    Wp, Hp = extent or (_extent(st, root, True), _extent(st, root, False))
    W, H = Wp / cw, Hp / ch                 # the window in cells

    def count(n, h):
        if n is None:
            return 0
        if _leaf(n):
            return 1
        a, b = count(n['one'], h), count(n['two'], h)
        return a + b if n['h'] == h else max(a, b)

    def has(n, k):
        if n is None:
            return False
        if _leaf(n):
            return n in wins and kind(wins[n]) == k
        return has(n['one'], k) or has(n['two'], k)

    def only(n, k):
        if n is None:
            return True
        if _leaf(n):
            return n in wins and kind(wins[n]) == k
        return only(n['one'], k) and only(n['two'], k)

    def reach(n, h):
        """A real window under n with no split of direction h between."""
        if n is None:
            return None
        if _leaf(n):
            return n if n > 0 else None     # a foreseen pane has no id yet
        if n['h'] == h:
            return None
        a = reach(n['one'], h)
        return a if a is not None else reach(n['two'], h)

    columns = len(ai_columns(ai_area(st))) if has(root, 'ai') else 0
    left = TREE_COLS + ((W - TREE_COLS) / (columns + 1) if wide else 0)

    def target(n):
        one, two = n['one'], n['two']
        if one is None or two is None:
            return None
        if n['h']:
            if has(one, 'editor'):
                return left / W
            a, b = count(one, True), count(two, True)
        else:
            if has(two, 'term') and only(two, 'term') and not only(one, 'term'):
                return 1 - FOLLOW_SHARE         # the terminals under the editor
            a, b = count(one, False), count(two, False)
        return a / (a + b)

    cmds = []
    todo = [root]
    while todo:
        n = todo.pop()
        if n is None or _leaf(n):
            continue
        todo += [n['one'], n['two']]
        t = target(n)
        if t is None:
            continue
        step = (cw + 1) / Wp if n['h'] else (ch + 1) / Hp
        # to the nearest step: within half a step of its ratio, so that the
        # keeper's look after (manage) finds nothing to move
        steps = round((min(max(t, 0.1), 0.9) - n['bias']) / step)
        if not steps:
            continue
        for sign, child in ((1, n['one']), (-1, n['two'])):
            w = reach(child, n['h'])
            if w is not None and also and _moved_by(also['pairs'], w, n['h']) != n['pair']:
                continue
            if w is not None:
                cmds.append(('resize-window', {'match': f'id:{w}', 'increment': sign * steps,
                                               'axis': 'horizontal' if n['h'] else 'vertical'}))
                break
    return cmds


def foresee_split(st, beside, k, h=True):
    """st as it will be once a pane of kind k opens to the right of window
    `beside`, or under it if not h (kitty: the window's place becomes a
    half-and-half split)."""
    st = copy.deepcopy(st)
    st['wins'][-1] = {'id': -1, 'user_vars': {'role': k}, 'columns': 0, 'lines': 0}

    def go(n):
        if n == beside:
            return {'h': h, 'bias': 0.5, 'one': beside, 'two': -1}
        if isinstance(n, dict):
            n['one'], n['two'] = go(n['one']), go(n['two'])
        return n
    st['pairs'] = go(st['pairs'])
    return st


def settle(st, gone, heir='var:role=editor'):
    """Window `gone` (in state st, taken before it closed) is closing: the
    moment its program has exited, focus heir and send the resizes for the
    state after, in one burst, so kitty lands everything at once. kitty takes
    the pane away 20-45 ms after the close; the program is watched (cheap)
    rather than kitty asked. A last look then mends anything left."""
    end = time.time() + 2
    pid = st['wins'].get(gone, {}).get('pid')
    while pid and time.time() < end:
        try:
            os.kill(pid, 0)
            time.sleep(0.002)
        except OSError:
            break
    burst([('focus-window', {'match': heir})]
          + plan(foresee_close(st, gone), extent(st), also=st, wide=is_wide(st)))
    while time.time() < end:
        now = tab_state()
        if now and gone not in now['wins']:
            burst(plan(now, wide=is_wide(now)))
            return
        time.sleep(0.005)


def foresee_close(st, gone):
    """st as it will be once window `gone` closes (kitty: its split goes,
    the other side takes its place and keeps its own ratios)."""
    st = copy.deepcopy(st)
    st['wins'].pop(gone, None)

    def go(n):
        if not isinstance(n, dict):
            return n
        if n['one'] == gone:
            return n['two']
        if n['two'] == gone:
            return n['one']
        n['one'], n['two'] = go(n['one']), go(n['two'])
        return n
    root = st['pairs']
    if isinstance(root, dict) and gone in (root['one'], root['two']):
        other = root['two'] if root['one'] == gone else root['one']
        st['pairs'] = other if isinstance(other, dict) else {**root, 'one': other, 'two': None}
    else:
        st['pairs'] = go(root)
    return st


def window(st):
    """What only a change of the window itself moves, not one of a split
    (a layout, or a border dragged by hand): its panes, and its width and
    height in cells."""
    if not st or not st['pairs']:
        return None
    return (sorted(st['wins']), _extent(st, st['pairs'], True) / st['cell'][0],
            _extent(st, st['pairs'], False) / st['cell'][1])


def same_window(a, b):
    """a and b (window) the same window: the same panes, the width and height
    to a cell a pane (each pane's own rounding to whole cells)."""
    return (bool(a and b) and a[0] == b[0]
            and abs(a[1] - b[1]) <= len(a[0]) and abs(a[2] - b[2]) <= len(a[0]))


def is_wide(st):
    """Whether the editor pane is wide, a file open in it: wider than the
    tree alone by more than a column's rounding."""
    return find(st, 'editor')[0]['columns'] > TREE_COLS + 1


def extent(st):
    return _extent(st, st['pairs'], True), _extent(st, st['pairs'], False)


def leaves(n):
    """The window ids of a split tree, left to right, top to bottom."""
    if n is None:
        return []
    if not isinstance(n, dict):
        return [n]
    return leaves(n['one']) + leaves(n['two'])


def key(action):
    """kitty's close-window and new-window keys, sent here by kitty.conf.
    Never on the editor pane: it is never closed or split (its close key goes
    to nvim, which closes the file in front). Close: any pane but the last
    AI pane or terminal. New: from an AI pane, another, where it goes. The
    change and every resize it calls for go to kitty as one burst."""
    st = tab_state()
    if not st:
        return
    # is_active: the pane focused in its window, whether or not the window
    # has the desktop's focus (is_focused wants both)
    focused = next((w for w in st['wins'].values() if w.get('is_active')), None)
    if not focused:
        return
    k = kind(focused)
    if k == 'editor':
        return
    if action == 'close':
        if k in ('ai', 'term') and len(find(st, k)) < 2:
            return
        # focus goes to the nearest pane of the same kind: kitty's own choice
        # can be the editor pane, where the next ctrl+shift+w closes a file
        same = [w for w in leaves(st['pairs']) if kind(st['wins'][w]) == k]
        i = same.index(focused['id'])
        rest = same[:i] + same[i + 1:]
        heir = f'id:{rest[max(i - 1, 0)]}' if rest else 'var:role=editor'
        kc('close-window', match=f"id:{focused['id']}")
        settle(st, focused['id'], heir)
    elif action == 'new':
        # another of the focused pane's kind (an AI pane, a terminal), where
        # its kind goes, not beside the focused one: splitting a middle pane
        # makes a split with no pane directly inside it, which kitty cannot
        # resize, so the row could not even out
        k = 'ai' if k == 'ai' else 'term'
        place = where(st, k)
        cwd = pane_cwd(focused) or os.path.expanduser('~')
        burst([('launch', new_pane(k, place, cwd))]
              + plan(foresee_split(st, place[0], k, place[1]), extent(st), wide=is_wide(st)))


def follow(folder):
    """alley --follow FOLDER (editor/alley.lua: the tree's selection): the
    first terminal to folder, only while its shell waits at its prompt (its
    foreground process the shell itself), typed in: the line cleared (ctrl-e,
    space, ctrl-u: bash rings at ctrl-u on an empty line), the cd, a space
    before it keeping it out of the shell's history, then ctrl-l, which
    clears the screen. Exits 1 when it typed nothing, so the tree tries
    again on its next move."""
    st = tab_state()
    terms = find(st, 'term') if st else []
    procs = terms[0].get('foreground_processes') or [] if terms else []
    cmd = (procs[-1].get('cmdline') or ['']) if procs else ['']
    if not terms or os.path.basename(cmd[0]).lstrip('-') not in SHELLS:
        sys.exit(1)
    kc('send-text', match=f"id:{terms[0]['id']}",
       data='text:\x05 \x15 cd -- ' + shlex.quote(folder) + '\r\x0c')


def alleys_nvim():
    """Alley's nvim: the one make install keeps with Alley's when the nvim on
    PATH is older than it needs (0.12), else the one on PATH."""
    data = os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share')
    own = os.path.join(data, 'alley', 'nvim', 'bin', 'nvim')
    return own if os.access(own, os.X_OK) else shutil.which('nvim')


def nvim_remote(*args):
    """A command to the editor panel's nvim, by its socket: its answer, None
    if it gave none. stdin from nowhere: on a terminal, nvim answers nothing."""
    try:
        r = subprocess.run([alleys_nvim() or 'nvim', '--server', nvim_sock(), *args],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


EDITOR_INIT = os.path.join(HERE, 'editor', 'init.lua')        # Alley's nvim


def vim_string(s):
    return "'" + s.replace("'", "''") + "'"


def editor_command(paths=(), line=None):
    """Alley's nvim on paths, the first in front, at line: its own
    (editor/init.lua, NVIM_APPNAME), so no config, distribution or plugin of
    the user's nvim comes in; listening on its socket, so Alley can hand it
    files."""
    return (['env', 'NVIM_APPNAME=alley-nvim', alleys_nvim() or 'nvim', '--listen', nvim_sock(),
             '-u', EDITOR_INIT] + ([f'+{line}'] if line else []) + list(paths))


def nvim_sock():
    path = _socket_path() or os.path.join(tempfile.gettempdir(), 'alley')
    return path + '.nvim'


def open_file(path, line=None):
    """path in the editor (alley --open), at line if given, which takes the
    focus: beside the tree, the pane widened (alley_edit, editor/alley.lua).
    An image too: kitty draws it there."""
    nvim_remote('--remote-expr', f'v:lua.alley_edit({vim_string(path)}, {int(line or 0)})')
    kc('focus-window', match='var:role=editor')


def kitten():
    """kitty's kitten, beside kitty: it draws images (icat), for the editor."""
    k = os.path.join(os.path.dirname(os.path.realpath(os.path.expanduser(kitty_exe()))), 'kitten')
    return k if os.access(k, os.X_OK) else shutil.which('kitten') or 'kitten'


def run_editor(target, first=None):
    """alley --editor: the editor pane. Its cell measured, the session's
    keeper (manage) forked off beside it, then this process becomes the
    editor, Alley's nvim with its tree. The pane's loop starts it again
    when it ends."""
    cell = measure_cell()
    editor_pid = os.getpid()
    if os.fork() == 0:
        os.setsid()                         # no part in the pane's hangup
        fd = os.open(os.devnull, os.O_RDWR)
        for i in (0, 1, 2):
            os.dup2(fd, i)
        manage(target, first, editor_pid)
        os._exit(0)
    root, folders = workspace_root(target)
    os.chdir(workspace_tree(target) if folders else root)   # the tree's folder: nvim's
    os.environ['ALLEY_ROOT'] = root         # the finder's and the search's
    os.environ['ALLEY_FOLDERS'] = '\n'.join(folders)
    os.environ['ALLEY_KITTEN'] = kitten()   # images, drawn by kitty in the editor
    os.environ['ALLEY_CELL'] = cell or ''   # their size in cells
    cmd = editor_command()
    os.execvp(cmd[0], cmd)


def manage(target, first, editor_pid):
    """The session's keeper, beside the editor: it adds the panes the session
    had (build), lays them out, opens its files (first, a file asked for, in
    front), then while the editor lives lays the panes out again once they
    have settled after a change of the window (another size, a pane opened
    or closed), and saves the session every SAVE_EVERY seconds. A split
    moved is no change to answer: one moved by hand stays where it was put,
    and one of its own layout stays as it landed, though the plan, from sizes
    kitty gives in cells, may land a pixel or a step off it; else each layout
    would call for the next (same_window)."""
    saved = opening(target)
    files = list(dict.fromkeys(([first] if first else []) + saved['files']))
    end = time.time() + 15
    while time.time() < end and not (os.path.exists(nvim_sock()) and build(load(target)[2], saved)):
        time.sleep(0.2)
    for f in reversed(files):               # the first opened last: in front
        open_file(f)
    layout()
    known = window(tab_state())             # the window, whatever its splits
    seen, changed_at, saved_at = None, None, time.time()
    while os.getppid() == editor_pid:       # the editor gone, its keeper goes
        time.sleep(0.3)
        now = time.time()
        st = tab_state()
        sizes = st and sorted((w['id'], w['columns'], w['lines']) for w in st['wins'].values())
        if sizes != seen:
            seen, changed_at = sizes, now
        elif changed_at and now - changed_at > 0.3:
            # settled: kitty's state in the midst of a change can look like
            # another layout
            changed_at = None
            now_window = window(st)
            if not same_window(known, now_window):
                layout()
            known = now_window
        if now - saved_at > SAVE_EVERY:
            save_state(target)
            saved_at = now


# ---------------------------------------------------------------- the session

def state_dir():
    return os.path.join(os.environ.get('XDG_STATE_HOME') or os.path.expanduser('~/.local/state'),
                        'alley')


def session_file(target):
    """Where target's session is kept: one file for each folder, file or workspace."""
    key = hashlib.sha1(target.encode('utf-8', 'surrogateescape')).hexdigest()[:16]
    return os.path.join(state_dir(), key + '.json')


def write_whole(path, text):
    """path holds text, or what it held: never half of it, should Alley be
    killed while writing, as it is when its window closes."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f'{path}.{os.getpid()}'
    with open(tmp, 'w') as fh:
        fh.write(text)
    os.replace(tmp, path)


def save_session(target, session):
    write_whole(session_file(target), json.dumps(dict(session, target=target), indent=1))


def conversation(s):
    """s if it is a conversation's id (a UUID, as claude's are), else None."""
    try:
        return str(uuid.UUID(s))
    except (TypeError, ValueError, AttributeError):
        return None


def column(n):
    """n as an AI pane's column (from 1); None if it is none."""
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else None


def pane_name(s):
    """s as an AI pane's name, on one line; None if it is none."""
    return ' '.join(s.split()) or None if isinstance(s, str) else None


def load_session(target):
    """target's session as saved, with only what still exists, and nothing
    else trusted: {'ai': [{'cwd', 'sid', 'name', 'column'}], 'terms': [cwd],
    'files': [path]}, all empty if none was saved."""
    try:
        with open(session_file(target)) as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        raw = {}
    if not isinstance(raw, dict) or raw.get('target') != target:
        raw = {}

    def folder(d):
        return d if isinstance(d, str) and os.path.isdir(d) else None

    return {'ai': [{'cwd': folder(p.get('cwd')), 'sid': conversation(p.get('sid')),
                    'name': pane_name(p.get('name')), 'column': column(p.get('column'))}
                   for p in raw.get('ai') or [] if isinstance(p, dict)],
            'terms': [folder(d) for d in raw.get('terms') or []],
            'files': [f for f in raw.get('files') or [] if isinstance(f, str) and os.path.isfile(f)]}


def opening(target):
    """The session target opens with: as saved, or the first time (no AI
    pane saved) a workspace's own AI panes (workspace_ai); its AI panes
    arranged."""
    saved = load_session(target)
    return dict(saved, ai=arranged(saved['ai'] or workspace_ai(target)))


def arranged(panes):
    """AI panes in the order they open: those with a column first, the
    columns numbered 1, 2, ... in their order, each column's first pane
    before any column's second (where: a new column goes only beside a
    column of one pane), each column's top to bottom; then those without."""
    rank = {c: i for i, c in enumerate(sorted({p['column'] for p in panes if p.get('column')}), 1)}
    panes = [dict(p, column=rank.get(p.get('column'))) for p in panes]
    heads = {}
    for i, p in enumerate(panes):
        if p['column']:
            heads.setdefault(p['column'], i)

    def order(ip):
        i, p = ip
        return (2, 0, i) if not p['column'] else (heads[p['column']] != i, p['column'], i)
    return [p for _, p in sorted(enumerate(panes), key=order)]


def pid_file(target):
    """Where the pid of the kitty showing target is kept, beside its session."""
    return session_file(target)[:-len('.json')] + '.pid'


def already_open(target):
    """Whether an Alley shows target already (its kitty, by the pid kept in
    pid_file, answering, its editor pane on target): its window is focused,
    as a second one would resume the same conversations twice and save over
    the same session."""
    try:
        with open(pid_file(target)) as fh:
            pid = int(fh.read())
    except (OSError, ValueError):
        return False
    mine = os.environ.get('KITTY_LISTEN_ON')
    os.environ['KITTY_LISTEN_ON'] = f'unix:/tmp/alley-{pid}'
    try:
        st = tab_state()
        editor = ' '.join(find(st, 'editor')[0].get('cmdline') or []) if st and find(st, 'editor') else ''
        if f'--editor {shlex.quote(target)}' not in editor:
            return False
        kc('focus-window', match='var:role=editor')
        return True
    finally:
        if mine is None:
            os.environ.pop('KITTY_LISTEN_ON')
        else:
            os.environ['KITTY_LISTEN_ON'] = mine


def remember(target):
    """target is the session a bare `alley` opens next."""
    write_whole(os.path.join(state_dir(), 'last'), target)


def last_target():
    """The session Alley had open last, if it is still there."""
    try:
        with open(os.path.join(state_dir(), 'last')) as fh:
            target = fh.read()
    except OSError:
        return None
    return target if target and os.path.exists(target) else None


def pane_cwd(w):
    """The folder a pane is in: its foreground program's (a terminal's shell
    after a cd), not that of the loop kitty started."""
    for p in w.get('foreground_processes') or []:
        if p.get('cwd'):
            return p['cwd']
    return w.get('cwd')


NVIM_FILES = "join([expand('%:p')] + map(getbufinfo({'buflisted': 1}), 'v:val.name'), \"\\n\")"


def editor_files():
    """The files the editor has open, the one in front first, as nvim says;
    None when it does not answer."""
    answer = nvim_remote('--remote-expr', NVIM_FILES)
    if answer is None:
        return None
    return list(dict.fromkeys(f for f in answer.splitlines() if os.path.isfile(f)))


def save_state(target):
    """Save what reopening target should bring back; nothing while the panes
    are coming or going (the last AI pane is always there), or while the
    editor does not answer."""
    st = tab_state()
    if not st or not find(st, 'ai'):
        return
    files = editor_files()
    if files is None:
        return
    cols = ai_columns(ai_area(st))
    save_session(target, {
        'ai': [{'cwd': pane_cwd(w), 'sid': w.get('user_vars', {}).get('sid'),
                'name': w.get('user_vars', {}).get('name'), 'column': i}
               for i, col in enumerate(cols, 1) for w in (st['wins'][x] for x in col if x in st['wins'])],
        'terms': [pane_cwd(w) for w in find(st, 'term')],
        'files': files})


# ---------------------------------------------------------------- the workspace

def workspace(path):
    """The workspace file at path, parsed, or None if it is not one: a JSON
    object with a "folders" list. VS Code's whole-line // comments and
    trailing commas are allowed."""
    try:
        with open(path) as fh:
            text = fh.read()
        text = re.sub(r'^\s*//.*$', '', text, flags=re.M)
        text = re.sub(r',(\s*[}\]])', r'\1', text)
        data = json.loads(text)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get('folders'), list) else None


def load(target):
    """(title, folders, home) for a folder or a workspace file. A folder shows
    its contents (folders None); a workspace only the folders it lists, by
    name, their paths relative to the file. home is where the panes start."""
    target = os.path.abspath(os.path.expanduser(target))
    if os.path.isdir(target):
        return os.path.basename(target.rstrip('/')) + '/', None, target
    base = os.path.dirname(target)
    folders = []
    for f in (workspace(target) or {}).get('folders', []):
        if not isinstance(f, dict) or not isinstance(f.get('path'), str):
            continue                        # e.g. VS Code's remote "uri" entries
        path = os.path.normpath(os.path.join(base, os.path.expanduser(f['path'])))
        folders.append((f.get('name') or os.path.basename(path), path))
    title = os.path.splitext(os.path.basename(target))[0]
    return title, folders, folders[0][1] if folders else base


def workspace_ai(target):
    """A workspace file's "ai" list: the AI panes it opens the first time,
    in its first folder, each named ("name"), in a claude conversation to
    resume ("resume", its id) or a new one, and in a column ("column", from
    1) if it says. An entry not an object is skipped; a bad id, or one
    already taken, gets a new conversation."""
    data = workspace(target) if os.path.isfile(target) else None
    entries = data.get('ai') if data else None
    home, panes, taken = load(target)[2], [], set()
    for a in entries if isinstance(entries, list) else []:
        if not isinstance(a, dict):
            continue
        sid = conversation(a.get('resume'))
        sid = None if sid in taken else sid
        taken.add(sid)
        panes.append({'cwd': home, 'sid': sid, 'name': pane_name(a.get('name')),
                      'column': column(a.get('column'))})
    return panes


def workspace_root(target):
    """(root, folders): the folder the finder and the search start in, and
    for a workspace the folders it lists, which they keep to (nvim is told
    them in ALLEY_FOLDERS): root then holds them all."""
    _, folders, home = load(target)
    paths = [true_path(p) for _, p in folders or []]
    return (os.path.commonpath(paths) if paths else home), paths


def true_path(path):
    """path as the disk has it: links followed, and on macOS, whose disks
    take Projects for projects, each name in the case it was made with, so
    two ways of writing one folder are one folder."""
    path = os.path.realpath(path)
    if hasattr(fcntl, 'F_GETPATH'):         # macOS
        try:
            fd = os.open(path, os.O_RDONLY)
            try:
                path = os.fsdecode(fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024)).rstrip(b'\0'))
            finally:
                os.close(fd)
        except OSError:
            pass
    return path


def workspace_tree(target):
    """The folder the editor's tree shows for a workspace: one of its own,
    named as the workspace, made afresh under Alley's state with a link to
    each of its folders, by name (a second of a name numbered), so the tree
    shows the workspace's name and its folders, nothing above them."""
    title, folders, _ = load(target)
    tree = os.path.join(state_dir(), 'workspaces', hashlib.sha1(target.encode()).hexdigest()[:16], title)
    shutil.rmtree(os.path.dirname(tree), ignore_errors=True)    # links, never what they lead to
    os.makedirs(tree)
    used = set()
    for name, path in folders:
        name = name.replace('/', '-').strip('.') or os.path.basename(path)
        n, i = name, 1
        while n in used:
            i += 1
            n = f'{name} {i}'
        used.add(n)
        os.symlink(true_path(path), os.path.join(tree, n))
    return tree


def repo_top(d):
    """The top of the git repository holding folder d (the nearest folder
    with a .git: a folder, or a file in a worktree); d itself outside any."""
    up = d
    while True:
        if os.path.exists(os.path.join(up, '.git')):
            return up
        if os.path.dirname(up) == up:
            return d
        up = os.path.dirname(up)


# ---------------------------------------------------------------- the tree

_ignored = {}   # folder -> (mtime, names git ignores there)
_git = []       # [path to a real git, or None], found once


def measure_cell():
    """The cell in pixels, WxH, from this pane's terminal; kitty is told it as
    the pane's user var cell, for plan() to size steps exactly."""
    try:
        rows, cols, xp, yp = struct.unpack('HHHH', fcntl.ioctl(
            sys.stdout.fileno(), termios.TIOCGWINSZ, b'\0' * 8))
    except OSError:
        return
    if cols and rows and xp and yp:
        cell = f'{xp // cols}x{yp // rows}'
        kc('set-user-vars', match=f"id:{os.environ.get('KITTY_WINDOW_ID', '0')}", var=[f'cell={cell}'])
        return cell


# ---------------------------------------------------------------- the finder, the search

def pick(what):
    """alley --pick find|search (ctrl+alt+p, ctrl+alt+f): the editor's own
    picker (editor/init.lua: mini.pick), a file of the workspace by name or a
    line holding a text, floating in the editor, which takes the focus."""
    nvim_remote('--remote-send', f'<C-\\><C-N><Cmd>lua alley_pick("{what}")<CR>')
    kc('focus-window', match='var:role=editor')


KITTY_PLACES = ('~/.local/kitty.app/bin/kitty', '/Applications/kitty.app/Contents/MacOS/kitty')


def kitty_exe():
    """kitty itself: this python when it is kitty's own, else on PATH or in
    its macOS app."""
    if os.path.basename(sys.executable).startswith('kitty'):
        return sys.executable
    return shutil.which('kitty') or next(
        (k for k in KITTY_PLACES if os.access(os.path.expanduser(k), os.X_OK)), 'kitty')


def kitty_version(kitty):
    """(major, minor) of the kitty at path kitty; None if it does not say."""
    try:
        out = subprocess.run([kitty, '--version'], stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.match(r'kitty (\d+)\.(\d+)', out)
    return (int(m[1]), int(m[2])) if m else None


def nvim_version(nvim):
    """(major, minor) of the nvim at path nvim; None if it does not say."""
    try:
        out = subprocess.run([nvim, '--version'], stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.match(r'NVIM v(\d+)\.(\d+)', out)
    return (int(m[1]), int(m[2])) if m else None


def user_kitty_conf():
    """The user's own kitty.conf, where kitty itself would look for it."""
    dirs = [os.environ.get('KITTY_CONFIG_DIRECTORY'),
            os.path.join(os.environ.get('XDG_CONFIG_HOME') or '~/.config', 'kitty'),
            '~/Library/Preferences/kitty']
    for d in filter(None, dirs):
        p = os.path.expanduser(os.path.join(d, 'kitty.conf'))
        if os.path.isfile(p):
            return p
    return None


def open_alley(target):
    """Open target (docs/workspace.md): write the session and become kitty:
    the editor | an AI pane (the editor's keeper adds the others, build).
    Nothing in it ends for good: the editor comes back if it fails, an AI
    pane goes AI -> shell -> AI. The shell that ran
    alley gets its prompt back at once, unless ALLEY_DEBUG is set."""
    target = os.path.realpath(os.path.expanduser(target))
    if not os.path.exists(target):
        sys.exit(f'alley: {target}: no such file or folder')
    first = None                            # a file to open once the panes are up
    if os.path.isfile(target) and workspace(target) is None:
        first, target = target, repo_top(os.path.dirname(target))
    _, _, home = load(target)
    if already_open(target):
        return
    kitty = os.path.expanduser(kitty_exe())
    if not shutil.which(kitty):
        sys.exit('alley: kitty not found')
    version = kitty_version(kitty)
    if version and version < KITTY_MIN:
        sys.exit(f'alley: {kitty} is kitty {version[0]}.{version[1]}; Alley needs '
                 f'{KITTY_MIN[0]}.{KITTY_MIN[1]} or later (make install gets it)')
    # nvim is the editor and its tree: without it Alley has neither
    nvim = alleys_nvim()
    version = nvim and nvim_version(nvim)
    if not version or version < NVIM_MIN:
        sys.exit(f'alley: Alley needs nvim {NVIM_MIN[0]}.{NVIM_MIN[1]} or later (make install gets it)')
    if not os.environ.get('ALLEY_DEBUG'):
        # like any app: the prompt back at once, and kitty's log (notes on
        # codes the programs in the panes send) kept out of that shell
        if os.fork():
            os._exit(0)
        os.setsid()
        fd = os.open(os.devnull, os.O_RDWR)
        for i in (0, 1, 2):
            os.dup2(fd, i)
    os.environ.setdefault('ALLEY_AI', 'claude')
    os.environ['ALLEY_DIR'] = HERE          # kitty.conf's keys find us by it
    os.environ['ALLEY_TREE_WIDTH'] = str(TREE_COLS)   # the editor's tree, as wide
    # exec keeps our pid, so kitty's will be this one: its socket's name
    os.environ['ALLEY_SOCKET'] = f'unix:/tmp/alley-{os.getpid()}'
    write_whole(pid_file(target), str(os.getpid()))   # already_open
    # the first AI pane as saved (or as the workspace has it); the editor's
    # keeper adds the rest (manage, build)
    saved = opening(target)
    remember(target)
    a = (saved['ai'] or [{}])[0]
    sid = a.get('sid') or str(uuid.uuid4())
    q = shlex.quote
    named = f'--var {q("name=" + a["name"])} --title {q(a["name"])} ' if a.get('name') else ''
    edit = ' '.join(q(x) for x in me('--editor', target, *([first] if first else [])))
    session = os.path.join(tempfile.gettempdir(), f'alley-{os.getpid()}.session')
    with open(session, 'w') as fh:
        fh.write(f'layout splits\ncd {home}\n'
                 f'launch --var role=editor --title Alley sh -c {q(f"while :; do {edit}; sleep 1; done")}\n'
                 f'launch --var role=ai --var sid={sid} {named}--cwd {q(a.get("cwd") or home)} '
                 f'--location=vsplit sh -c {q(ai_loop(sid))}\n')
    if os.fork() == 0:                      # tidy the session file away later
        os.setsid()
        time.sleep(10)
        os.unlink(session)
        os._exit(0)
    conf = user_kitty_conf()
    # kitty takes its icon from its config folder: for Alley's window,
    # Alley's (icon/), the user's kitty.conf named all the same; the shells
    # in it get the user's own folder back (env), so a kitty run there is
    # the user's. On Linux its own class, which make install's desktop entry
    # gives the icon, for desktops that take icons from there (GNOME)
    mine = os.environ.get('KITTY_CONFIG_DIRECTORY')
    os.environ['KITTY_CONFIG_DIRECTORY'] = os.path.join(HERE, 'icon')
    args = [kitty] + (['--config', conf] if conf else []) + [
        '--config', os.path.join(HERE, 'kitty.conf'),
        '-o', f'env=KITTY_CONFIG_DIRECTORY={mine}' if mine else 'env=KITTY_CONFIG_DIRECTORY',
        *(['--class', 'alley'] if sys.platform.startswith('linux') else []),
        '--title', 'Alley', '--start-as', os.environ.get('ALLEY_START_AS') or 'maximized',
        '--directory', home, '--session', session]
    os.execv(kitty, args)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == '--editor':
        run_editor(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
    elif cmd == '--key':
        key(sys.argv[2])
    elif cmd == '--follow':
        follow(sys.argv[2])
    elif cmd == '--shell':
        shell()
    elif cmd == '--layout':
        layout({'wide': True, 'narrow': False}.get(sys.argv[2]) if len(sys.argv) > 2 else None)
    elif cmd == '--ai':
        ai(sys.argv[2])
    elif cmd == '--open':
        open_file(os.path.abspath(sys.argv[2]))
    elif cmd == '--pick':
        pick(sys.argv[2])
    elif cmd in ('-h', '--help'):
        print(__doc__)
    else:
        open_alley(cmd or last_target() or os.getcwd())


if __name__ == '__main__':
    main()
