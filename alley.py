#!/usr/bin/env python3
"""Alley (Alley Kitty): an IDE made of kitty panes. A tree on the left, AI panes on
the right, a terminal that follows the tree. Needs only kitty: it runs on any
python 3, kitty's own built-in one included, with nothing but the standard library.

  alley [TARGET]         open Alley on TARGET: a folder, a workspace file, or
                         any other file (its repository, the file open), as
                         it was left; default the session open last, else
                         the current folder. docs/workspace.md

Its own commands, run by the session and kitty.conf:

  alley --tree TARGET [FILE]   the tree view (the left pane)
  alley --layout               put every pane back to its size
  alley --shell                the user's shell with Alley's prompt
  alley --viewer [+LINE] FILE... | --pick find|search
                               the editor panel: an image shown, else the editor
                               (ALLEY_EDITOR, nvim, vim or vi), at LINE; or its picker
  alley --ai SID               ALLEY_AI, in the AI pane's conversation SID
  alley --pick find|search     the editor's picker: a file by name, a line holding a text
  alley --reveal FILE          FILE selected in the tree (the editor, going to it)
  alley --image FILE           an image, until a key (over the editor)
  alley --key close|new        close / new window: never the tree, never the
                               last AI pane or the last terminal

Panes are known by the kitty user var `role` (tree, ai, term, viewer), not by
title, because shells retitle their windows. The oldest terminal follows the tree.
"""
import copy
import fcntl
import glob
import hashlib
import json
import os
import re
import select
import shlex
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
import tty
import uuid

TREE_COLS = 34          # the tree's width, in cells
VIEWER_SHARE = 0.55     # the viewer's share of the space right of the tree
FOLLOW_SHARE = 0.30     # the bottom terminal's share of the height
AI_PANES = 1            # AI panes at the start; ctrl+shift+enter adds more
GIT_EVERY = 5           # seconds between looks at git, while the tree is idle
SAVE_EVERY = 5          # seconds between saves of the session, likewise
KITTY_MIN = (0, 42)     # the oldest kitty Alley is made and tested on
HIDE = {'.git', '__pycache__', 'node_modules', '.venv', '.mypy_cache', '.pytest_cache'}
SHELLS = {'bash', 'zsh', 'fish', 'sh', 'dash'}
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
    """A pane's kind, from the kitty user var `role`: tree, ai, term, viewer, or
    overlay (an image over the editor, outside the layout)."""
    return w.get('user_vars', {}).get('role') or 'term'


def tab_state():
    """The tab holding the tree: its windows by id, its split tree (kitty's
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
            if not any(kind(w) == 'tree' for w in wins.values()):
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
            cell = (8, 17)                  # until the tree has measured it
            for w in wins.values():
                if kind(w) == 'tree':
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


def new_pane(k, cwd, sid=None):
    """kitty's launch of a pane of kind k, ai or term, in folder cwd, after
    the active one. An AI pane gets its conversation, sid or a new one."""
    if k == 'ai':
        sid = sid or str(uuid.uuid4())
        var, args = ['role=ai', f'sid={sid}'], ['sh', '-c', ai_loop(sid)]
    else:
        var, args = ['role=term'], ['sh', '-c', TERM_LOOP]
    return {'type': 'window', 'location': 'vsplit', 'cwd': cwd, 'var': var, 'args': args}


TERM_LOOP = f'while :; do {SHELL_CMD} || sleep 1; done'   # a terminal outlives exit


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
    """The session lays down tree | ai over term; the rest is added from here,
    each beside the newest of its kind (kitty 0.32 splits only beside the
    active window, which a session file cannot choose): AI panes up to
    AI_PANES or as many as were saved, and the saved terminals, each in the
    folder and conversation it had."""
    st = tab_state()
    if not st or not find(st, 'ai') or not find(st, 'term'):
        return False
    want = {'ai': saved['ai'] + [{}] * (AI_PANES - len(saved['ai'])),
            'term': [{'cwd': d} for d in saved['terms']]}
    for k in ('ai', 'term'):
        for p in want[k][len(find(st, k)):]:
            kc('focus-window', match=f"id:{find(st, k)[-1]['id']}")
            kc('launch', **new_pane(k, p.get('cwd') or root, p.get('sid')))
            st = tab_state()
    kc('focus-window', match='var:role=tree')
    return True


def layout():
    """Every split to its ratio, in one burst. False until the panes exist."""
    st = tab_state()
    if not st or not st['pairs']:
        return False
    if st['layout'] == 'splits':
        burst(plan(st))
    return True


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


def plan(st, extent=None, also=None, viewer=False, landed=None):
    """The resizes that put every split at its ratio, whatever panes have
    been opened or closed. st may be foreseen (foresee_*); extent is then the
    window's (width, height) in pixels from before the change. With also (the
    state before a close), a resize goes only through a window that moves the
    same split in both, so it lands right whether or not kitty has taken the
    closed pane away yet. With viewer, room is made for a viewer about to
    open (open_file); landed, a dict, gets where each split moved will land.
      the tree TREE_COLS wide; the viewer VIEWER_SHARE of the rest;
      the terminals' row under the AI row, FOLLOW_SHARE of the height;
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

    left = TREE_COLS + (VIEWER_SHARE * (W - TREE_COLS) if viewer or has(root, 'viewer') else 0)

    def target(n):
        one, two = n['one'], n['two']
        if one is None or two is None:
            return None
        if n['h']:
            if has(one, 'tree'):
                return left / W if n is root else TREE_COLS / max(left, 1)
            a, b = count(one, True), count(two, True)
        else:
            if has(two, 'term') and only(two, 'term') and not only(one, 'term'):
                return 1 - FOLLOW_SHARE         # the terminals' row along the bottom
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
        steps = int((min(max(t, 0.1), 0.9) - n['bias']) / step)   # never past it
        if not steps:
            continue
        for sign, child in ((1, n['one']), (-1, n['two'])):
            w = reach(child, n['h'])
            if w is not None and also and _moved_by(also['pairs'], w, n['h']) != n['pair']:
                continue
            if w is not None:
                cmds.append(('resize-window', {'match': f'id:{w}', 'increment': sign * steps,
                                               'axis': 'horizontal' if n['h'] else 'vertical'}))
                if landed is not None:
                    landed[n['pair']] = n['bias'] + steps * step
                break
    return cmds


def foresee_split(st, beside, k, landed=None):
    """st as it will be once a pane of kind k opens to the right of window
    `beside` (kitty: the window's place becomes a half-and-half split), and
    its splits where resizes sent before it put them (landed, from plan)."""
    st = copy.deepcopy(st)
    st['wins'][-1] = {'id': -1, 'user_vars': {'role': k}, 'columns': 0, 'lines': 0}

    def go(n):
        if n == beside:
            return {'h': True, 'bias': 0.5, 'one': beside, 'two': -1}
        if isinstance(n, dict):
            n['bias'] = (landed or {}).get(n['pair'], n['bias'])
            n['one'], n['two'] = go(n['one']), go(n['two'])
        return n
    st['pairs'] = go(st['pairs'])
    return st


def settle(st, gone, heir='var:role=tree', gone_now=False):
    """Window `gone` (in state st, taken before it closed) is closing: the
    moment its program has exited, focus heir and send the resizes for the
    state after, in one burst, so kitty lands everything at once. kitty takes
    the pane away 20-45 ms after the close; the program is watched (cheap)
    rather than kitty asked. A last look then mends anything left. gone_now:
    the caller knows it has just gone."""
    end = time.time() + 2
    pid = None if gone_now else st['wins'].get(gone, {}).get('pid')
    while pid and time.time() < end:
        try:
            os.kill(pid, 0)
            time.sleep(0.002)
        except OSError:
            break
    burst([('focus-window', {'match': heir})]
          + plan(foresee_close(st, gone), extent(st), also=st))
    while time.time() < end:
        now = tab_state()
        if now and gone not in now['wins']:
            burst(plan(now))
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


def window_size(st):
    """What tells the window's size: the tree's height (it has the whole
    height) and the cell. Its width tells only by the tree's: see resized."""
    return find(st, 'tree')[0]['lines'], st['cell']


def resized(st, was):
    """Whether the window changed size or cell since window_size was `was`:
    its height or cell changed, or kitty has scaled the tree off its width,
    as it scales every split when the window changes. Alley's own changes
    (a pane opening, closing) leave the tree TREE_COLS wide and the window
    as it was; the sum of the panes' widths would not do, as it moves with
    their borders."""
    return window_size(st) != was or abs(find(st, 'tree')[0]['columns'] - TREE_COLS) > 1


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
    Never on the tree: it is never closed or split. Close: any pane but the
    last AI pane or the last terminal; in the editor panel, the file in
    front (close_in_editor). New: another of the focused pane's
    kind, an AI pane by an AI pane, else a terminal. The change and every
    resize it calls for go to kitty as one burst."""
    st = tab_state()
    if not st:
        return
    # is_active: the pane focused in its window, whether or not the window
    # has the desktop's focus (is_focused wants both)
    focused = next((w for w in st['wins'].values() if w.get('is_active')), None)
    if not focused or kind(focused) == 'tree':
        return
    k = kind(focused)
    if action == 'close':
        if k == 'viewer' and close_in_editor():
            return
        if k in ('ai', 'term') and len(find(st, k)) < 2:
            return
        # focus goes to the nearest pane of the same kind (the tree after the
        # viewer): kitty's own choice can be the tree, where the next
        # ctrl+shift+w does nothing and closing seems to stop
        same = [w for w in leaves(st['pairs']) if kind(st['wins'][w]) == k]
        i = same.index(focused['id'])
        rest = same[:i] + same[i + 1:]
        heir = f'id:{rest[max(i - 1, 0)]}' if rest else 'var:role=tree'
        kc('close-window', match=f"id:{focused['id']}")
        settle(st, focused['id'], heir)
    elif action == 'new':
        if k != 'ai':
            k = 'term'
        # after the last pane of its kind, not beside the focused one: splitting
        # a middle pane makes a split with no pane directly inside it, which
        # kitty cannot resize, so the row could not even out
        last = [w for w in leaves(st['pairs']) if kind(st['wins'][w]) == k][-1]
        cwd = focused.get('cwd') or os.path.expanduser('~')
        burst([('focus-window', {'match': f'id:{last}'}), ('launch', new_pane(k, cwd))]
              + plan(foresee_split(st, last, k), extent(st)))


def close_in_editor():
    """The close key in the editor panel, when nvim runs there: the file in
    front closes, its tab (editor/alley.lua), not the panel; the last one
    closes the editor, and with it the panel. nvim asks first about changes
    not saved. False when no nvim listens there."""
    if not os.path.exists(nvim_sock()):
        return False
    # typed, as by hand, so that nvim may ask; a config of the user's own,
    # with no Alley tabs, closes the editor
    close = ('<C-\\><C-N><Cmd>lua (_G.alley_tab_close or function() vim.cmd("confirm quit") end)'
             '(vim.api.nvim_get_current_buf())<CR>')
    return nvim_remote('--remote-send', close) is not None


def editor():
    """The viewer's editor, and whether it is the user's own: ALLEY_EDITOR,
    run as it is; else the first of Alley's nvim, vim, vi found (vi is on
    every Linux and macOS), which Alley sets up (editor_command)."""
    if os.environ.get('ALLEY_EDITOR'):
        return shlex.split(os.environ['ALLEY_EDITOR']), True
    return [next((e for e in (alleys_nvim(), shutil.which('vim'), shutil.which('vi')) if e), 'vi')], False


def alleys_nvim():
    """Alley's nvim: the one make install keeps with Alley's when the nvim on
    PATH is older than its plugins need (0.11.3), else the one on PATH."""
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


EDITOR_COLOURS = os.path.join(HERE, 'editor', 'alley.vim')
EDITOR_INIT = os.path.join(HERE, 'editor', 'init.lua')        # Alley's nvim


def vim_string(s):
    return "'" + s.replace("'", "''") + "'"


def editor_command(paths, line=None, pick=None):
    """The editor on paths, the first in front, at line; with pick, the
    picker opens at once (alley --pick, Alley's nvim only). nvim listens on
    its socket, so the tree can hand it files. Alley's nvim is its own
    (editor/init.lua, NVIM_APPNAME): no config, distribution or plugin of the
    user's nvim comes in. vim keeps the user's vimrc, with line numbers set
    before it, which it can unset, and Alley's colours after it, unless it
    chose its own; vi has neither --cmd nor colours. ALLEY_EDITOR is run as
    it is."""
    ed, own = editor()
    name = os.path.basename(ed[0])
    if name == 'nvim':
        ed += ['--listen', nvim_sock()]
        if not own:
            ed = ['env', 'NVIM_APPNAME=alley-nvim'] + ed + ['-u', EDITOR_INIT]
    elif name == 'vim' and not own:
        ed += ['--cmd', 'set number',
               '-c', f"if !exists('g:colors_name') | execute 'source' fnameescape({vim_string(EDITOR_COLOURS)}) | endif"]
    if pick and name == 'nvim' and not own:
        ed += ['-c', pick_command(pick).replace('<Cmd>', '').replace('<CR>', '')]
    return ed + ([f'+{line}'] if line else []) + list(paths)


def nvim_sock():
    path = _socket_path() or os.path.join(tempfile.gettempdir(), 'alley')
    return path + '.nvim'


def vi_escape(path):
    """path as vi's :e reads it: a backslash before what vi would expand."""
    return re.sub(r'([ \t%#|"\\\'!*?\[{}$`<])', r'\\\1', path)


IMAGES = ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.tif', '.tiff')


def is_image(path):
    return path.lower().endswith(IMAGES)


def view_fifo():
    """Where a viewer showing images listens for the next file."""
    return nvim_sock()[:-len('.nvim')] + '.view'


def hand_to_viewer(path):
    """Give path to a viewer showing images, if one is listening."""
    try:
        fd = os.open(view_fifo(), os.O_WRONLY | os.O_NONBLOCK)
    except OSError:                         # none there, or nobody reading
        return False
    os.write(fd, (path + '\n').encode())
    os.close(fd)
    return True


def open_file(path, more=(), line=None):
    """path in the editor panel, at line if given, which takes the focus:
    handed to the panel if one is open, else a new panel beside the tree,
    with the files more behind it (a session reopened). An image goes to a
    panel showing images, or over the editor for a moment, since an editor
    cannot show it."""
    st = tab_state()
    if not st:
        return
    view = find(st, 'viewer')
    sock = nvim_sock()
    if view:
        here = f"id:{view[0]['id']}"
        if is_image(path) and not hand_to_viewer(path):   # over the editor, a key away
            burst([('focus-window', {'match': here}),
                   ('launch', {'type': 'overlay', 'var': ['role=overlay'],
                               'args': me('--image', path)})])
            return
        if not is_image(path) and not hand_to_viewer(path):
            if os.path.exists(sock):        # nvim: it opens the file itself
                nvim_remote('--remote', path)
                if line:
                    nvim_remote('--remote-expr', f"execute('normal! {int(line)}Gzz')")
            else:                           # vim, vi: typed in, as by hand
                at = f'+{int(line)} ' if line else ''
                kc('send-text', match=here, data='text:\x1b:e ' + at + vi_escape(path) + '\r')
        kc('focus-window', match=here)
        return
    open_panel(st, me('--viewer', *([f'+{int(line)}'] if line else []), path, *more),
               os.path.dirname(path))


def open_panel(st, args, cwd):
    """A new editor panel beside the tree, running args, which takes the
    focus; and every split to its new ratio, in one burst. The room comes
    first, while the tree is a pane of the window's main split: once the
    viewer is beside it, with the AI row and the terminals' row both split
    too, no pane could move that split (kitty moves a pane's nearest split of
    the direction)."""
    for left in (nvim_sock(), view_fifo()):     # left by a viewer that died
        if os.path.exists(left):
            os.unlink(left)
    tree = find(st, 'tree')[0]['id']
    landed = {}
    burst(plan(st, viewer=True, landed=landed)
          + [('focus-window', {'match': f'id:{tree}'}),
             ('launch', {'type': 'window', 'location': 'vsplit',
                         'var': ['role=viewer'], 'cwd': cwd, 'args': args})]
          + plan(foresee_split(st, tree, 'viewer', landed), extent(st)))


def kitten():
    """kitty's kitten, beside kitty: it draws images (icat)."""
    k = os.path.join(os.path.dirname(os.path.realpath(os.path.expanduser(kitty_exe()))), 'kitten')
    return k if os.access(k, os.X_OK) else shutil.which('kitten') or 'kitten'


def show_images(path, listen):
    """Show image path fitted to the pane, its name on the last line, until a
    key: q, Esc or Enter. With listen, files handed over by the tree arrive
    on view_fifo(): an image replaces the one shown, any other file is
    returned for the editor. Returns that file, or None."""
    fifo = None
    if listen:
        try:
            os.mkfifo(view_fifo())
        except FileExistsError:
            pass
        fifo = os.open(view_fifo(), os.O_RDONLY | os.O_NONBLOCK)
        keep = os.open(view_fifo(), os.O_WRONLY | os.O_NONBLOCK)   # no EOF between writers
    try:
        with Screen() as scr:
            while True:
                if scr.resized:
                    scr.resized = False
                    w, h = scr.size()
                    scr.write('\x1b[2J')
                    subprocess.run([kitten(), 'icat', '--stdin=no', '--clear', '--scale-up',
                                    f'--place={w}x{h - 1}@0x0', path],
                                   stdout=sys.stdout, stderr=subprocess.DEVNULL)
                    name = f' {os.path.basename(path)}    q closes'
                    scr.write(f'\x1b[{h};1H{FAINT}{name[:w - 1]}{RESET}')
                ready = select.select([scr.fd] + ([fifo] if fifo else []), [], [], 0.5)[0]
                if scr.fd in ready and any(k in ('q', '\x1b', 'enter') for k in scr.events(0)):
                    return None
                if fifo in ready:
                    for line in os.read(fifo, 4096).decode().splitlines():
                        if not is_image(line):
                            return line
                        path, scr.resized = line, True
    finally:
        if fifo:
            os.close(fifo)
            os.close(keep)
            os.unlink(view_fifo())


def viewer(paths, line=None, pick=None):
    """The editor panel: images shown, other files in the editor, the first
    in front, at line; or the editor alone, its picker open (alley --pick)."""
    path, more = (paths[0], paths[1:]) if paths else (None, [])
    while path and is_image(path):
        path = show_images(path, listen=True)
    if path or pick:
        subprocess.call(editor_command([path, *more] if path else [], line, pick))
    # the panel closes as we return: the resizes go the moment we do, so
    # the tree never fills the panel's place
    st, mine = tab_state(), int(os.environ.get('KITTY_WINDOW_ID', '0'))
    if st and mine in st['wins']:
        when_gone(lambda: settle(st, mine, gone_now=True))


def when_gone(job):
    """Run job the moment this process exits, from a forked copy (instant,
    where a new python takes 40 ms). It learns that by a pipe, which ends as
    we exit; our pid would linger until kitty reaps us, which is when kitty
    takes the pane away: too late."""
    r, w = os.pipe()
    if os.fork() == 0:
        os.close(w)
        os.setsid()                         # outlive the pane's hangup
        fd = os.open(os.devnull, os.O_RDWR)
        for i in (0, 1, 2):
            os.dup2(fd, i)
        os.read(r, 1)                       # returns when we exit
        job()
        os._exit(0)
    os.close(r)                             # w stays open until we exit


def follow(path):
    """cd the follow pane to path, but only while it sits at a bare shell."""
    st = tab_state()
    terms = find(st, 'term') if st else []
    if not terms:
        return False
    f = terms[0]                            # the oldest terminal follows
    for p in f.get('foreground_processes', []):
        cmd = (p.get('cmdline') or ['?'])[0]
        if os.path.basename(cmd).lstrip('-') not in SHELLS:
            return False
    q = "'" + path.replace("'", "'\\''") + "'"
    # end, space, ctrl-u: clears whatever was half typed (bash rings its bell
    # at ctrl-u on an empty line, hence the space). The cd starts with a space,
    # which keeps it out of bash's history; ctrl-l after it clears the screen,
    # so moving about the tree leaves no trail of cds
    kc('send-text', match=f"id:{f['id']}", data='text:\x05 \x15 cd -- ' + q + '\r\x0c')
    return True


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


def load_session(target):
    """target's session as saved, with only what still exists, and nothing
    else trusted: {'tree': {...}, 'ai': [{'cwd', 'sid'}], 'terms': [cwd],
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

    def sid(s):
        try:
            return str(uuid.UUID(s))
        except (TypeError, ValueError, AttributeError):
            return None
    tree = raw.get('tree') if isinstance(raw.get('tree'), dict) else {}
    return {'tree': {'open': [d for d in tree.get('open') or [] if folder(d)],
                     'sel': tree.get('sel') if isinstance(tree.get('sel'), str) else None,
                     'dots': tree.get('dots') is True},
            'ai': [{'cwd': folder(p.get('cwd')), 'sid': sid(p.get('sid'))}
                   for p in raw.get('ai') or [] if isinstance(p, dict)],
            'terms': [folder(d) for d in raw.get('terms') or []],
            'files': [f for f in raw.get('files') or [] if isinstance(f, str) and os.path.isfile(f)]}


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


def editor_files(st, opened):
    """The files the editor panel has open, the one in front first: nvim
    says; any other editor, the last one the tree opened. None when the
    panel is closed."""
    if not find(st, 'viewer'):
        return []
    if os.path.exists(nvim_sock()):
        answer = nvim_remote('--remote-expr', NVIM_FILES)
        if answer is not None:
            return list(dict.fromkeys(f for f in answer.splitlines() if os.path.isfile(f)))
    return [opened] if opened else []


def save_state(target, tree, opened):
    """Save what reopening target should bring back. tree is the tree's own
    state, taken where the tree runs; nothing is saved while the panes are
    coming or going (the last AI pane and terminal are always there)."""
    st = tab_state()
    if not st or not find(st, 'ai') or not find(st, 'term'):
        return
    save_session(target, {
        'tree': tree,
        'ai': [{'cwd': pane_cwd(w), 'sid': w.get('user_vars', {}).get('sid')} for w in find(st, 'ai')],
        'terms': [pane_cwd(w) for w in find(st, 'term')],
        'files': editor_files(st, opened)})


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


def git():
    """A real git, or None: macOS's /usr/bin/git is a stub that asks to
    install Xcode's tools, so it counts only once they are there."""
    if not _git:
        g = shutil.which('git')
        if g and sys.platform == 'darwin' and os.path.realpath(g) == '/usr/bin/git':
            if subprocess.run(['xcode-select', '-p'], capture_output=True).returncode:
                g = None
        _git.append(g)
    return _git[0]


def ignored(d, names):
    """The names in folder d that git ignores (none outside a repo).
    Asked once per folder and again only when the folder changes."""
    try:
        mtime = os.stat(d).st_mtime
    except OSError:
        return set()
    hit = _ignored.get(d)
    if hit and hit[0] == mtime:
        return hit[1]
    if not git():                           # no git: nothing drawn faint
        return set()
    r = subprocess.run([git(), '-C', d, 'check-ignore', '--stdin', '-z'],
                       input='\0'.join(names), capture_output=True, text=True)
    out = {n for n in r.stdout.split('\0') if n}  # not a repo: rc 128, nothing out
    _ignored[d] = (mtime, out)
    return out


def git_status(d):
    """What git says changed under folder d: ({path: letter}, {the folders
    holding a change, d among them, no higher}). Nothing outside a repo."""
    if not git():
        return {}, set()
    # no optional locks: a look must never take the index from the user's git
    r = subprocess.run([git(), '--no-optional-locks', '-C', d, 'status', '--porcelain', '-z', '--', '.'],
                       capture_output=True, text=True, errors='surrogateescape')
    if r.returncode:
        return {}, set()
    top = repo_top(d)                       # porcelain paths start at the repo's top
    codes, dirty = {}, set()
    fields = iter(r.stdout.split('\0'))
    for f in fields:
        if len(f) < 4:
            continue
        if f[0] in 'RC':
            next(fields, None)              # the name it had before
        path = os.path.join(top, f[3:].rstrip('/'))   # an untracked folder ends in /
        codes[path] = letter(f[:2])
        up = os.path.dirname(path)
        while up not in dirty and (up == d or up.startswith(d + os.sep)):
            dirty.add(up)
            up = os.path.dirname(up)
    return codes, dirty


def letter(xy):
    """One letter for git's two (index, work tree): ? untracked, U in
    conflict, A added, D deleted, R renamed, M changed."""
    if xy == '??':
        return '?'
    if 'U' in xy or xy in ('DD', 'AA'):
        return 'U'
    if xy[0] == 'A':
        return 'A'
    if 'D' in xy:
        return 'D'
    if xy[0] in 'RC':
        return 'R'
    return 'M'


def look_at_git(folders):
    """git_status of every folder, together."""
    codes, dirty = {}, set()
    for d in folders:
        c, dd = git_status(d)
        codes.update(c)
        dirty |= dd
    return codes, dirty


class Background:
    """job run in a thread, one run at a time: a slow git or nvim never holds
    the tree up. result is swapped whole, never changed in place, so the tree
    reads it without a lock."""
    def __init__(self, job, result=None):
        self.job, self.result = job, result
        self.busy, self.asked = None, 0.0

    def ask(self, now, *args):
        if self.busy and self.busy.is_alive():
            return
        self.asked = now
        self.busy = threading.Thread(target=self.run, args=args, daemon=True)
        self.busy.start()

    def run(self, *args):
        self.result = self.job(*args)


class Tree:
    HEAD = 1  # header lines

    def __init__(self, target):
        self.title, folders, self.home = load(target)
        if folders:
            self.tops = [p for _, p in folders]
            self.names = {p: n for n, p in folders}
        else:
            self.tops = None                # the folder's own contents
            self.names = {}
        self.bounds = self.tops or [self.home]
        # a folder of repositories, not one itself: its loose files are
        # clutter, so its top shows folders only
        self.collection = not self.tops and not os.path.exists(os.path.join(self.home, '.git')) \
            and any(os.path.exists(os.path.join(self.home, n, '.git')) for n in os.listdir(self.home))
        self.open = set()                   # everything starts collapsed
        self.dim = set()                    # paths git ignores, drawn faint
        self.git, self.dirty = {}, set()    # from look_at_git: changes, and the folders holding them
        self.sel = 0
        self.top = 0
        self.dots = False
        self.icons = True                   # kitty has them (Nerd Font, built in)
        self.rows = []
        self.refresh()

    def children(self, d, dirs_only=False):
        """Folders first, then files; what git ignores goes in self.dim."""
        try:
            names = os.listdir(d)
        except OSError:
            return []
        ents = []
        for n in names:
            if n in HIDE or (n.startswith('.') and not self.dots):
                continue
            p = os.path.join(d, n)
            isfile = not os.path.isdir(p)
            if isfile and dirs_only:
                continue
            ents.append((isfile, n.lower(), p))
        ents.sort()
        names = [os.path.basename(p) for _, _, p in ents]
        self.dim.update(os.path.join(d, n) for n in ignored(d, names))
        return [p for _, _, p in ents]

    def refresh(self):
        rows = []
        self.dim = set()

        def walk(d, depth):
            for p in self.children(d, dirs_only=depth == 0 and self.collection):
                rows.append((p, depth))
                if p in self.open:
                    walk(p, depth + 1)
        if self.tops:
            for p in self.tops:
                rows.append((p, 0))
                if p in self.open:
                    walk(p, 1)
        else:
            walk(self.home, 0)
        # a listed folder that is not there: shown faint, does nothing
        self.dim.update(p for p in self.tops or [] if not os.path.isdir(p))
        self.rows = rows
        self.sel = max(0, min(self.sel, len(rows) - 1))

    def state(self):
        """What a session keeps of the tree (load_session reads it back)."""
        return {'open': sorted(self.open), 'sel': self.current(), 'dots': self.dots}

    def restore(self, saved):
        self.dots = saved['dots']
        self.open = set(saved['open'])
        self.refresh()
        for i, (p, _) in enumerate(self.rows):
            if p == saved['sel']:
                self.sel = i

    def current(self):
        return self.rows[self.sel][0] if self.rows else self.home

    def toggle(self, p):
        self.open.symmetric_difference_update({p})
        self.refresh()

    def reveal(self, path):
        """Open the folders down to path and select it."""
        d = os.path.dirname(path)
        while any(d == b or d.startswith(b + os.sep) for b in self.bounds):
            self.open.add(d)
            d = os.path.dirname(d)
        self.refresh()
        for i, (p, _) in enumerate(self.rows):
            if p == path:
                self.sel = i

    def watched(self):
        """The folders whose git state the rows show: the tree's own, and the
        repos listed in it."""
        return [b for b in self.bounds if os.path.isdir(b)] + [
            p for p, _ in self.rows
            if p not in self.bounds and os.path.exists(os.path.join(p, '.git'))]

    def code(self, p):
        """git's letter for p: its own, or that of an untracked folder it is in."""
        if p in self.git:
            return self.git[p]
        d = os.path.dirname(p)
        while d != os.path.dirname(d):
            if self.git.get(d) == '?':
                return '?'
            d = os.path.dirname(d)
        return ''

    def where(self):
        """The repo holding the selection (its top, where .git is);
        outside any repo, the selected folder."""
        p = self.current()
        d = p if os.path.isdir(p) else os.path.dirname(p)
        up = d
        while any(up == b or up.startswith(b + os.sep) for b in self.bounds):
            if os.path.exists(os.path.join(up, '.git')):  # a dir, or a file in a worktree
                return up
            up = os.path.dirname(up)
        return d

    def frame(self, w, h):
        """The whole tree as one string of terminal codes, w x h cells."""
        body = h - self.HEAD
        if self.sel < self.top:
            self.top = self.sel
        elif self.sel >= self.top + body:
            self.top = self.sel - body + 1
        out = [SYNC_ON, '\x1b[H', BOLD_UNDER, (' ' + self.title)[:w - 1].ljust(w - 1), RESET]
        for i, (p, depth) in enumerate(self.rows[self.top:self.top + body]):
            out += [f'\x1b[{i + 1 + self.HEAD};1H\x1b[K', self.row(p, depth, w, self.top + i == self.sel)]
        out += ['\x1b[J', SYNC_OFF]
        return ''.join(out)

    def row(self, p, depth, w, selected):
        """One row, w - 1 cells: mark, icon, name, and at the right edge git's
        letter, or a dot for a folder holding changes. A repo is told by its
        name's colour alone; its branch is in the terminal's prompt."""
        name = self.names.get(p) or os.path.basename(p)
        isdir = os.path.isdir(p)
        repo = isdir and os.path.exists(os.path.join(p, '.git'))
        code = self.code(p)
        changed = bool(code) or p in self.dirty
        if repo:
            look = REPO_DIRTY if changed else REPO_CLEAN
        elif code:
            look = GIT[code]
        else:
            look = GIT['M'] if changed else ''
        hint, hint_look = (code or '●', GIT[code or 'M']) if changed else ('', '')
        glyph, tint = icon(p, p in self.open) if self.icons else ('', '')
        if p in self.dim:
            look = tint = IGNORED
            hint = ''
        if selected:                        # a bar under the row, its colours kept
            look, tint, hint_look = look + SELECTED, (tint or look) + SELECTED, hint_look + SELECTED
        lead = '  ' * depth + (('▾ ' if p in self.open else '▸ ') if isdir else '  ')
        room = w - 1 - (len(hint) + 1 if hint else 0)
        left = (lead + glyph + name)[:room]
        if hint or selected:
            left = left.ljust(room)
        a, b = len(lead), len(lead) + len(glyph)
        parts = [(left[:a], look), (left[a:b], tint or look), (left[b:], look)]
        if hint:
            parts.append((' ' + hint, hint_look))
        runs = []
        for text, colour in parts:          # one code for each run of one colour
            if runs and runs[-1][0] == colour:
                runs[-1][1] += text
            elif text:
                runs.append([colour, text])
        return ''.join(colour + text + RESET for colour, text in runs)


# terminal codes, plain ECMA-48 (curses is not in every python, kitty's own
# among them); the frame goes between kitty's synchronized-update marks so it
# never shows half drawn
SYNC_ON, SYNC_OFF = '\x1b[?2026h', '\x1b[?2026l'
RESET, BOLD_UNDER, FAINT = '\x1b[0m', '\x1b[1;4m', '\x1b[2m'


def rgb(c, ground=38):
    """The code for colour c, '#rrggbb': the text's, or with ground 48 the
    background's."""
    return '\x1b[%d;2;%d;%d;%dm' % (ground, *(int(c[i:i + 2], 16) for i in (1, 3, 5)))


# The tree's colours in Alley's theme; kitty.conf gives the window the rest of it
THEME = {'selected_bg': '#393939', 'modified': '#3ddbd9', 'ignored': '#8d8d8d',
         'added': '#98c379', 'deleted': '#e06c75', 'untracked': '#42be65', 'renamed': '#3ddbd9',
         'folder': '#dcb67a'}
SELECTED, IGNORED = rgb(THEME['selected_bg'], 48), rgb(THEME['ignored'])
# git's letters (letter()) and their colours; a folder holding changes takes
# M's, a repo is bold, green when clean
GIT = {k: rgb(THEME[c]) for k, c in {'M': 'modified', 'A': 'added', '?': 'untracked',
                                   'D': 'deleted', 'U': 'deleted', 'R': 'renamed'}.items()}
REPO_CLEAN, REPO_DIRTY = '\x1b[1m' + rgb(THEME['added']), '\x1b[1m' + GIT['M']

# The tree's icons are Nerd Font glyphs, which kitty draws whatever the
# user's own font: it has them built in (0.36 and later).
FOLDER_ICONS = {'closed': '\uf07b', 'open': '\uf07c'}
FILE_ICON = ('\uf15b', '#6d8086')
ICONS = [  # glyph, colour, the file names and extensions it is for
    ('\ue606', '#ffbc03', '.py .pyx .pyi requirements.txt setup.py pyproject.toml'),
    ('\ue60c', '#f1e05a', '.js .mjs .cjs'),
    ('\ue628', '#3178c6', '.ts'),
    ('\ue625', '#61dafb', '.jsx .tsx'),
    ('\ue60e', '#e34c26', '.html .htm'),
    ('\ue614', '#563d7c', '.css'),
    ('\ue603', '#c6538c', '.scss .sass'),
    ('\ue60b', '#cbcb41', '.json'),
    ('\ue71e', '#cb3837', 'package.json'),
    ('\ue607', '#cb171e', '.yaml .yml .toml'),
    ('\uf121', '#e37933', '.xml'),
    ('\ue609', '#519aba', '.md .markdown README'),
    ('\uf15c', '#6d8086', '.txt'),
    ('\uf489', '#89e051', '.sh .bash .zsh Makefile'),
    ('\ue627', '#00add8', '.go'),
    ('\ue739', '#cc342d', '.rb'),
    ('\ue7a8', '#dea584', '.rs'),
    ('\ue608', '#b07219', '.java'),
    ('\ue634', '#a97bff', '.kt'),
    ('\ue61e', '#599eff', '.c'),
    ('\ue61e', '#a074c4', '.h'),
    ('\ue61d', '#599eff', '.cpp'),
    ('\ue61d', '#a074c4', '.hpp'),
    ('\ue622', '#f05138', '.swift'),
    ('\ue620', '#51a0cf', '.lua'),
    ('\uf472', '#dad8d8', '.sql'),
    ('\ue702', '#f14c28', '.gitignore .gitattributes .gitmodules'),
    ('\uf023', '#6d8086', '.env .lock'),
    ('\uf308', '#0db7ed', 'Dockerfile .dockerignore .dockerfile'),
    ('\uf0e3', '#d0bf41', 'LICENSE'),
    ('\uf1c1', '#b30b00', '.pdf'),
    ('\uf1c6', '#6d8086', '.zip .tar .gz .xz'),
    ('\uf03e', '#a074c4', ' '.join(IMAGES + ('.svg',))),
    ('\ue66a', '#91dc47', '.clj .cljs .cljc .edn'),
    ('\ue69a', '#844fba', '.tf .tfvars'),
]
FILE_ICONS = {k: (g, c) for g, c, keys in ICONS for k in keys.split()}


def icon(p, is_open):
    """The tree's icon for p, a space after it, and its colour code: a
    folder's, a repo's too (its name tells its state), open or closed; a
    file's by its name, then its extension."""
    if os.path.isdir(p):
        return FOLDER_ICONS['open' if is_open else 'closed'] + ' ', rgb(THEME['folder'])
    n = os.path.basename(p)
    g, c = FILE_ICONS.get(n) or FILE_ICONS.get(os.path.splitext(n)[1].lower()) or FILE_ICON
    return g + ' ', rgb(c)
KEYS = re.compile(r'\x1b\[<(\d+);(\d+);(\d+)([Mm])|\x1b\]alley-reveal;([^\x07]*)\x07'
                  r'|\x1b[\[O][0-9;]*[A-Za-z~]|\x1b|.', re.S)
NAMED = {'A': 'up', 'B': 'down', 'C': 'right', 'D': 'left', 'H': 'home', 'F': 'end',
         '1~': 'home', '4~': 'end', '5~': 'pgup', '6~': 'pgdn'}


def keys_in(data):
    """What terminal input data holds: names ('up', 'enter', ...), characters,
    ('mouse', button, row) for presses (SGR reports; releases dropped), or
    ('reveal', path), the finder's word to the tree (REVEAL)."""
    out = []
    for m in KEYS.finditer(data):
        s = m.group(0)
        if m.group(1):
            if m.group(4) == 'M':
                out.append(('mouse', int(m.group(1)), int(m.group(3))))
        elif m.group(5) is not None:
            out.append(('reveal', m.group(5)))
        elif s.startswith('\x1b') and len(s) > 2:
            out.append(NAMED.get(s[2:], NAMED.get(s[-1], '')))
        elif s in '\r\n':
            out.append('enter')
        else:
            out.append(s)
    return out


class Screen:
    """The tree's terminal: raw keys, the alternate screen, mouse reports
    (SGR: press, release, wheel), the cursor hidden; all put back on exit."""

    def __init__(self):
        self.modes = ['1000', '1006']

    def __enter__(self):
        self.fd = sys.stdin.fileno()
        self.saved = termios.tcgetattr(self.fd)
        tty.setraw(self.fd)                 # ctrl-c is a key here, not an end
        self.resized = True
        signal.signal(signal.SIGWINCH, lambda *_: setattr(self, 'resized', True))
        self.write('\x1b[?1049h\x1b[?25l' + ''.join(f'\x1b[?{m}h' for m in self.modes))
        return self

    def __exit__(self, *_):
        self.write(''.join(f'\x1b[?{m}l' for m in self.modes) + '\x1b[?25h\x1b[?1049l')
        termios.tcsetattr(self.fd, termios.TCSADRAIN, self.saved)

    def write(self, s):
        os.write(sys.stdout.fileno(), s.encode())

    def size(self):
        s = os.get_terminal_size(self.fd)
        return s.columns, s.lines

    def events(self, timeout):
        """What came in within timeout seconds (keys_in)."""
        try:
            if not select.select([self.fd], [], [], timeout)[0]:
                return []
            data = os.read(self.fd, 4096).decode('utf-8', 'replace')
        except InterruptedError:            # a resize
            return []
        return keys_in(data)


def measure_cell():
    """The cell in pixels, from the tree's own terminal; kitty is told it as
    the tree pane's user var cell=WxH, for plan() to size steps exactly."""
    try:
        rows, cols, xp, yp = struct.unpack('HHHH', fcntl.ioctl(
            sys.stdout.fileno(), termios.TIOCGWINSZ, b'\0' * 8))
    except OSError:
        return
    if cols and rows and xp and yp:
        kc('set-user-vars', match='var:role=tree', var=[f'cell={xp // cols}x{yp // rows}'])


def run_tree(target, first=None):
    """The tree, and from it the session: built as saved (first, a file
    asked for, in front of the files saved), then saved every SAVE_EVERY
    seconds while idle, once the panes are all up."""
    t = Tree(target)
    saved = load_session(target)
    t.restore(saved['tree'])
    files = list(dict.fromkeys(([first] if first else []) + saved['files']))
    opened = files[0] if files else None    # the last file the tree opened
    git = Background(look_at_git, ({}, set()))
    git.ask(time.time(), t.watched())
    saver = Background(save_state)
    with Screen() as scr:
        laid_out, started = False, time.time()
        window = None                       # its size when last laid out (window_size)
        look_at = None                      # when to see if the window changed (a resize)
        sent, moved_at, last_scan, shown = None, 0.0, time.time(), None
        while True:
            if scr.resized:
                scr.resized = False
                measure_cell()              # the font size may have changed
                shown = None                # drawn again, the screen cleared first
                # once the panes have settled: kitty's state in the midst of
                # a change (a pane opening) can look like another window
                look_at = time.time() + 0.3
            w, h = scr.size()
            t.git, t.dirty = git.result
            f = t.frame(w, h)
            if f != shown:                  # draw only what changed
                # after a resize, the screen cleared too: kitty rewraps old
                # lines. In the frame's synchronized update, never shown blank
                scr.write(f if shown is not None else f.replace(SYNC_ON, SYNC_ON + '\x1b[2J', 1))
                shown = f
            evs = scr.events(0.15)
            now = time.time()
            if not laid_out and now - started < 6:
                if build(t.home, saved) and layout():
                    laid_out = True
                    st = tab_state()
                    window = window_size(st) if st else None
                    saver.asked = now           # first saved once the files are open too
                    kc('focus-window', match='var:role=tree')
                    if first:                   # alley FILE: shown
                        t.reveal(first)
                    if files:
                        open_file(files[0], files[1:])
            if laid_out and look_at and now >= look_at:
                # the window itself changed (another monitor, unmaximized, the
                # font's size): kitty has scaled every pane, so lay them out
                # again. Alley's own resizes leave the window as it was
                look_at = None
                st = tab_state()
                if st and st['pairs'] and st['layout'] == 'splits' and resized(st, window):
                    window = window_size(st)
                    layout()
            if not evs and now - last_scan > 2:     # see files made meanwhile
                t.refresh()
                last_scan = now
            if not evs and now - git.asked > GIT_EVERY:
                git.ask(now, t.watched())
            if laid_out and not evs and now - saver.asked > SAVE_EVERY:
                saver.ask(now, target, t.state(), opened)
            before = t.sel
            for k in evs:
                last = len(t.rows) - 1
                if k in ('down', 'j'):
                    t.sel = min(t.sel + 1, last)
                elif k in ('up', 'k'):
                    t.sel = max(t.sel - 1, 0)
                elif k == 'pgdn':
                    t.sel = min(t.sel + h - 2, last)
                elif k == 'pgup':
                    t.sel = max(t.sel - h + 2, 0)
                elif k in ('home', 'g'):
                    t.sel = 0
                elif k in ('end', 'G'):
                    t.sel = last
                elif k in ('enter', 'right', 'l'):
                    p = t.current()
                    if os.path.isdir(p):
                        t.toggle(p)
                    elif k == 'enter' and os.path.isfile(p):
                        open_file(p)
                        opened = p
                elif k in ('left', 'h'):
                    p = t.current()
                    if p in t.open:
                        t.toggle(p)
                    else:
                        parent = os.path.dirname(p)
                        for i, (q, _) in enumerate(t.rows):
                            if q == parent:
                                t.sel = i
                elif k == '.':
                    t.dots = not t.dots
                    t.refresh()
                elif k == 'r':
                    _ignored.clear()        # a .gitignore may have changed
                    t.refresh()
                    git.ask(now, t.watched())
                elif k == 'L':
                    layout()
                elif isinstance(k, tuple) and k[0] == 'reveal':   # from the finder
                    t.reveal(k[1])
                    opened = k[1]
                elif isinstance(k, tuple):  # ('mouse', button, row)
                    _, button, row = k
                    if button == 64:        # wheel
                        t.sel = max(t.sel - 3, 0)
                    elif button == 65:
                        t.sel = min(t.sel + 3, last)
                    elif button == 0:       # left press
                        i = t.top + row - 1 - t.HEAD
                        if 0 <= i <= last:
                            t.sel = i
                            p = t.current()
                            if os.path.isdir(p):
                                t.toggle(p)
                            elif os.path.isfile(p):
                                open_file(p)
                                opened = p
            if t.sel != before:
                moved_at = now
            # follow after the cursor has rested a moment, not on every step
            if t.rows and now - moved_at > 0.25 and t.where() != sent:
                if follow(t.where()):
                    sent = t.where()


# where kitty's own installer puts it (Linux, macOS)
# ---------------------------------------------------------------- the finder, the search

REVEAL = '\x1b]alley-reveal;{}\x07'      # typed into the tree: select this file (reveal)


def reveal(path):
    """path selected in the tree, its folders opened (alley --reveal: the
    editor, as it goes to another file)."""
    kc('send-text', match='var:role=tree', data='text:' + REVEAL.format(path))


def pick(what):
    """alley --pick find|search (ctrl+alt+p, ctrl+alt+f): the editor's own
    picker (editor/init.lua: mini.pick), a file of the workspace by name or a
    line holding a text, floating in the editor panel; the panel opened for
    it when closed. Only Alley's nvim has one."""
    if not os.path.exists(nvim_sock()):
        st = tab_state()
        if st and not find(st, 'viewer') and alleys_nvim():
            home = load(os.environ.get('ALLEY_TARGET') or os.getcwd())[2]
            open_panel(st, me('--viewer', '--pick', what), home)
        return
    nvim_remote('--remote-send', '<C-\\><C-N>' + pick_command(what))
    kc('focus-window', match='var:role=viewer')


def pick_command(what):
    """What nvim runs for pick: alley_pick (editor/init.lua) in the workspace's folder."""
    home = load(os.environ.get('ALLEY_TARGET') or os.getcwd())[2]
    return f'<Cmd>lua alley_pick("{what}", [==[{home}]==])<CR>'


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
    tree | ai over term (the tree adds any other AI panes, build). Nothing in
    it ends for good: the tree comes back if it fails, an AI pane goes AI ->
    shell -> AI, a terminal gets a new shell after exit. The shell that ran
    alley gets its prompt back at once, unless ALLEY_DEBUG is set."""
    target = os.path.realpath(os.path.expanduser(target))
    if not os.path.exists(target):
        sys.exit(f'alley: {target}: no such file or folder')
    first = None                            # a file to open once the panes are up
    if os.path.isfile(target) and workspace(target) is None:
        first, target = target, repo_top(os.path.dirname(target))
    _, _, home = load(target)
    kitty = os.path.expanduser(kitty_exe())
    if not shutil.which(kitty):
        sys.exit('alley: kitty not found')
    version = kitty_version(kitty)
    if version and version < KITTY_MIN:
        sys.exit(f'alley: {kitty} is kitty {version[0]}.{version[1]}; Alley needs '
                 f'{KITTY_MIN[0]}.{KITTY_MIN[1]} or later (make install gets it)')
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
    os.environ['ALLEY_TARGET'] = target     # and the finder, the workspace
    # exec keeps our pid, so kitty's will be this one: its socket's name
    os.environ['ALLEY_SOCKET'] = f'unix:/tmp/alley-{os.getpid()}'
    # the first AI pane and terminal as saved; the tree adds the rest (build)
    saved = load_session(target)
    remember(target)
    a = (saved['ai'] or [{}])[0]
    sid = a.get('sid') or str(uuid.uuid4())
    q = shlex.quote
    tree = ' '.join(q(x) for x in me('--tree', target, *([first] if first else [])))
    session = os.path.join(tempfile.gettempdir(), f'alley-{os.getpid()}.session')
    with open(session, 'w') as fh:
        fh.write(f'layout splits\ncd {home}\n'
                 f'launch --var role=tree --title Alley sh -c {q(f"while :; do {tree}; sleep 1; done")}\n'
                 f'launch --var role=ai --var sid={sid} --cwd {q(a.get("cwd") or home)} '
                 f'--location=vsplit sh -c {q(ai_loop(sid))}\n'
                 f'launch --var role=term --cwd {q((saved["terms"] or [None])[0] or home)} '
                 f'--location=hsplit sh -c {q(TERM_LOOP)}\n')
    if os.fork() == 0:                      # tidy the session file away later
        os.setsid()
        time.sleep(10)
        os.unlink(session)
        os._exit(0)
    conf = user_kitty_conf()
    args = [kitty] + (['--config', conf] if conf else []) + [
        '--config', os.path.join(HERE, 'kitty.conf'),
        '--title', 'Alley', '--start-as', os.environ.get('ALLEY_START_AS') or 'maximized',
        '--directory', home, '--session', session]
    os.execv(kitty, args)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == '--tree':
        signal.signal(signal.SIGINT, signal.SIG_IGN)   # ctrl-c never ends the tree
        run_tree(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
    elif cmd == '--key':
        key(sys.argv[2])
    elif cmd == '--shell':
        shell()
    elif cmd == '--layout':
        layout()
    elif cmd == '--viewer':
        args = sys.argv[2:]
        if args[:1] == ['--pick']:
            viewer([], pick=args[1])
        else:
            line = int(args.pop(0)[1:]) if args and args[0].startswith('+') else None
            viewer([os.path.abspath(p) for p in args], line=line)
    elif cmd == '--ai':
        ai(sys.argv[2])
    elif cmd == '--reveal':
        reveal(os.path.abspath(sys.argv[2]))
    elif cmd == '--pick':
        pick(sys.argv[2])
    elif cmd == '--image':
        show_images(os.path.abspath(sys.argv[2]), listen=False)
    elif cmd in ('-h', '--help'):
        print(__doc__)
    else:
        open_alley(cmd or last_target() or os.getcwd())


if __name__ == '__main__':
    main()
