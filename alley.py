#!/usr/bin/env python3
"""Alley (Alley Kitty): an IDE made of kitty panes. A tree on the left, AI panes on
the right, a terminal that follows the tree.

  alley.py tree TARGET   the tree view (runs in the left pane); TARGET is a folder
                         or a VS Code style workspace .json (only its folders shown)
  alley.py home TARGET   where the panes start: the folder, or the .json's first folder
  alley.py layout        put every pane back to its size
  alley.py viewer FILE   the editor pane: nvim; on quit it closes with the resizes
  alley.py key ACTION    close / new window: never the tree, never the last AI
                         pane or the last terminal

Panes are known by the kitty user var `role` (tree, ai, term, viewer), not by
title, because shells retitle their windows. The oldest terminal follows the tree.
"""
import copy
import curses
import fcntl
import json
import os
import re
import signal
import socket
import struct
import subprocess
import sys
import termios
import time

TREE_COLS = 34          # the tree's width, in cells
VIEWER_SHARE = 0.55     # the viewer's share of the space right of the tree
FOLLOW_SHARE = 0.30     # the bottom terminal's share of the height
HIDE = {'.git', '__pycache__', 'node_modules', '.venv', '.mypy_cache', '.pytest_cache'}
SHELLS = {'bash', 'zsh', 'fish', 'sh', 'dash'}
ME = os.path.abspath(__file__)


# ---------------------------------------------------------------- kitty glue

def _socket_path():
    # panes get the socket in KITTY_LISTEN_ON; kitty's background launches
    # (the keys in kitty.conf) do not, but their parent is kitty itself, and
    # kitty.conf names the socket by kitty's pid
    addr = os.environ.get('KITTY_LISTEN_ON') or f'unix:/tmp/alley-{os.getppid()}'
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
    """A pane's kind, from the kitty user var `role`: tree, ai, term or viewer."""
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
            return {'wins': wins, 'pairs': pairs, 'layout': tab.get('layout'), 'cell': cell}
    return None


def find(st, k):
    """The panes of kind k, oldest first."""
    return sorted((w for w in st['wins'].values() if kind(w) == k), key=lambda w: w['id'])


def ai_loop(ai):
    """An AI pane's command: the AI, a shell when it exits, the AI again when
    the shell exits; exit alone never closes the pane (alley.py key does)."""
    return f'while :; do {ai}; "$SHELL"; done'


TERM_LOOP = 'while :; do "$SHELL" || sleep 1; done'   # a terminal outlives exit


def build(root):
    """The session lays down tree | ai over term. kitty 0.32 splits only
    beside the active window, so the AI row is finished from here: each new
    AI pane beside the newest."""
    st = tab_state()
    if not st or not find(st, 'ai') or not find(st, 'term'):
        return False
    ai = os.environ.get('ALLEY_AI', 'claude')
    for _ in range(3 - len(find(st, 'ai'))):
        kc('focus-window', match=f"id:{find(st, 'ai')[-1]['id']}")
        kc('launch', type='window', location='vsplit', var=['role=ai'],
           cwd=root, args=['sh', '-c', ai_loop(ai)])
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


def plan(st, extent=None, also=None):
    """The resizes that put every split at its ratio, whatever panes have
    been opened or closed. st may be foreseen (foresee_*); extent is then the
    window's (width, height) in pixels from before the change. With also (the
    state before a close), a resize goes only through a window that moves the
    same split in both, so it lands right whether or not kitty has taken the
    closed pane away yet.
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

    left = TREE_COLS + (VIEWER_SHARE * (W - TREE_COLS) if has(root, 'viewer') else 0)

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
                break
    return cmds


def foresee_split(st, beside, k):
    """st as it will be once a pane of kind k opens to the right of window
    `beside` (kitty: the window's place becomes a half-and-half split)."""
    st = copy.deepcopy(st)
    st['wins'][-1] = {'id': -1, 'user_vars': {'role': k}, 'columns': 0, 'lines': 0}

    def go(n):
        if n == beside:
            return {'h': True, 'bias': 0.5, 'one': beside, 'two': -1}
        if isinstance(n, dict):
            n['one'], n['two'] = go(n['one']), go(n['two'])
        return n
    st['pairs'] = go(st['pairs'])
    return st


def settle(st, gone, heir='var:role=tree'):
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
    last AI pane or the last terminal. New: another of the focused pane's
    kind, an AI pane by an AI pane, else a terminal. The change and every
    resize it calls for go to kitty as one burst."""
    st = tab_state()
    if not st:
        return
    focused = next((w for w in st['wins'].values() if w.get('is_focused')), None)
    if not focused or kind(focused) == 'tree':
        return
    k = kind(focused)
    if action == 'close':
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
        if k == 'ai':
            args = ['sh', '-c', ai_loop(os.environ.get('ALLEY_AI', 'claude'))]
        else:
            k, args = 'term', ['sh', '-c', TERM_LOOP]
        # after the last pane of its kind, not beside the focused one: splitting
        # a middle pane makes a split with no pane directly inside it, which
        # kitty cannot resize, so the row could not even out
        last = [w for w in leaves(st['pairs']) if kind(st['wins'][w]) == k][-1]
        cwd = focused.get('cwd') or os.path.expanduser('~')
        burst([('focus-window', {'match': f'id:{last}'}),
               ('launch', {'type': 'window', 'location': 'vsplit', 'cwd': cwd,
                           'var': [f'role={k}'], 'args': args})]
              + plan(foresee_split(st, last, k), extent(st)))


def nvim_sock():
    run = os.environ.get('XDG_RUNTIME_DIR', '/tmp')
    return os.path.join(run, f"alley-{os.environ.get('KITTY_PID', '0')}.nvim")


def open_file(path):
    sock = nvim_sock()
    st = tab_state()
    if not st:
        return
    if find(st, 'viewer') and os.path.exists(sock):
        subprocess.run(['nvim', '--server', sock, '--remote', path],
                       capture_output=True)
        return
    if os.path.exists(sock):
        os.unlink(sock)                     # left by a viewer that died
    tree = find(st, 'tree')[0]['id']
    # beside the tree, and every split to its new ratio, in one burst
    burst([('focus-window', {'match': f'id:{tree}'}),
           ('launch', {'type': 'window', 'location': 'vsplit', 'keep_focus': True,
                       'var': ['role=viewer'], 'cwd': os.path.dirname(path),
                       'args': [sys.executable, ME, 'viewer', path]})]
          + plan(foresee_split(st, tree, 'viewer'), extent(st)))


def viewer(path):
    subprocess.call(['nvim', '--listen', nvim_sock(), path])
    # nvim has quit and the pane closes as we return. A forked copy (instant,
    # where a new python takes 40 ms) watches us go and sends the resizes
    # the same moment, so the tree never fills the viewer's place
    st, me = tab_state(), int(os.environ.get('KITTY_WINDOW_ID', '0'))
    if st and me in st['wins'] and os.fork() == 0:
        os.setsid()                         # outlive the pane's hangup
        fd = os.open(os.devnull, os.O_RDWR)
        for i in (0, 1, 2):
            os.dup2(fd, i)
        settle(st, me)
        os._exit(0)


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
    # end, space, ctrl-u: clears whatever was half typed. Bash rings its bell
    # at ctrl-u on an empty line, hence the space.
    kc('send-text', match=f"id:{f['id']}", data='text:\x05 \x15cd -- ' + q + '\r')
    return True


# ---------------------------------------------------------------- the workspace

def load(target):
    """(title, folders, home). A folder shows its contents (folders None);
    a VS Code style workspace .json shows only the folders it lists, by name,
    their paths relative to the file. home is where the panes start."""
    target = os.path.abspath(os.path.expanduser(target))
    if os.path.isdir(target):
        return os.path.basename(target.rstrip('/')) + '/', None, target
    with open(target) as fh:
        text = fh.read()
    text = re.sub(r'^\s*//.*$', '', text, flags=re.M)      # VS Code allows comments
    text = re.sub(r',(\s*[}\]])', r'\1', text)            # and trailing commas
    base = os.path.dirname(target)
    folders = []
    for f in json.loads(text).get('folders', []):
        path = os.path.normpath(os.path.join(base, os.path.expanduser(f['path'])))
        folders.append((f.get('name') or os.path.basename(path), path))
    title = os.path.splitext(os.path.basename(target))[0]
    return title, folders, folders[0][1] if folders else base


# ---------------------------------------------------------------- the tree

_ignored = {}   # folder -> (mtime, names git ignores there)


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
    r = subprocess.run(['git', '-C', d, 'check-ignore', '--stdin', '-z'],
                       input='\0'.join(names), capture_output=True, text=True)
    out = {n for n in r.stdout.split('\0') if n}  # not a repo: rc 128, nothing out
    _ignored[d] = (mtime, out)
    return out


def branch(repo):
    try:
        with open(os.path.join(repo, '.git', 'HEAD')) as fh:
            head = fh.read().strip()
    except OSError:
        return None
    return head.rsplit('/', 1)[-1] if head.startswith('ref:') else head[:8]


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
        self.open = set(self.tops or [])
        self.dim = set()                    # paths git ignores, drawn faint
        self.sel = 0
        self.top = 0
        self.dots = False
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
            # the workspace level holds only folders: its loose files are clutter
            for p in self.children(d, dirs_only=depth == 0):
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
        self.rows = rows
        self.sel = max(0, min(self.sel, len(rows) - 1))

    def current(self):
        return self.rows[self.sel][0] if self.rows else self.home

    def toggle(self, p):
        self.open.symmetric_difference_update({p})
        self.refresh()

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

    def draw(self, scr):
        h, w = scr.getmaxyx()
        scr.erase()
        body = h - self.HEAD
        if self.sel < self.top:
            self.top = self.sel
        elif self.sel >= self.top + body:
            self.top = self.sel - body + 1
        title = ' ' + self.title
        scr.addnstr(0, 0, title.ljust(w), w - 1, curses.A_BOLD | curses.A_UNDERLINE)
        for i, (p, depth) in enumerate(self.rows[self.top:self.top + body]):
            y = i + self.HEAD
            name = self.names.get(p) or os.path.basename(p)
            attr = curses.A_NORMAL
            if os.path.isdir(p):
                mark = '▾ ' if p in self.open else '▸ '
                b = branch(p)
                if b:
                    name += f'  ⎇ {b}'
                    attr = curses.A_BOLD | curses.color_pair(2)
                else:
                    attr = curses.color_pair(1)
            else:
                mark = '  '
            if p in self.dim:
                attr = curses.A_DIM
            line = '  ' * depth + mark + name
            if self.top + i == self.sel:
                attr |= curses.A_REVERSE
                line = line.ljust(w)
            scr.addnstr(y, 0, line, w - 1, attr)
        scr.noutrefresh()
        curses.doupdate()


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


def run_tree(scr, target):
    curses.curs_set(0)
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_BLUE, -1)
    curses.init_pair(2, curses.COLOR_YELLOW, -1)
    curses.mousemask(curses.ALL_MOUSE_EVENTS)
    curses.mouseinterval(0)
    scr.timeout(150)
    t = Tree(target)
    measure_cell()
    laid_out, started = False, time.time()
    sent, moved_at = None, 0.0
    b4 = getattr(curses, 'BUTTON4_PRESSED', 0)
    b5 = getattr(curses, 'BUTTON5_PRESSED', 0x200000)
    last_scan = time.time()
    while True:
        t.draw(scr)
        k = scr.getch()
        now = time.time()
        if not laid_out and now - started < 6:
            if build(t.home) and layout():
                laid_out = True
                kc('focus-window', match='var:role=tree')
        before = t.sel
        if k == -1:
            if now - last_scan > 2:       # see files made meanwhile
                t.refresh()
                last_scan = now
        elif k in (curses.KEY_DOWN, ord('j')):
            t.sel = min(t.sel + 1, len(t.rows) - 1)
        elif k in (curses.KEY_UP, ord('k')):
            t.sel = max(t.sel - 1, 0)
        elif k == curses.KEY_NPAGE:
            t.sel = min(t.sel + scr.getmaxyx()[0] - 2, len(t.rows) - 1)
        elif k == curses.KEY_PPAGE:
            t.sel = max(t.sel - scr.getmaxyx()[0] + 2, 0)
        elif k in (curses.KEY_HOME, ord('g')):
            t.sel = 0
        elif k in (curses.KEY_END, ord('G')):
            t.sel = len(t.rows) - 1
        elif k in (curses.KEY_ENTER, 10, 13, curses.KEY_RIGHT, ord('l')):
            p = t.current()
            if os.path.isdir(p):
                t.toggle(p)
            elif k in (curses.KEY_ENTER, 10, 13):
                open_file(p)
        elif k in (curses.KEY_LEFT, ord('h')):
            p = t.current()
            if p in t.open:
                t.toggle(p)
            else:
                parent = os.path.dirname(p)
                for i, (q, _) in enumerate(t.rows):
                    if q == parent:
                        t.sel = i
        elif k == ord('.'):
            t.dots = not t.dots
            t.refresh()
        elif k == ord('r'):
            _ignored.clear()                # a .gitignore may have changed
            t.refresh()
        elif k == ord('L'):
            layout()
        elif k == curses.KEY_RESIZE:
            measure_cell()                  # the font size may have changed
        elif k == curses.KEY_MOUSE:
            try:
                _, _, y, _, bs = curses.getmouse()
            except curses.error:
                continue
            if bs & b4:
                t.sel = max(t.sel - 3, 0)
            elif bs & b5:
                t.sel = min(t.sel + 3, len(t.rows) - 1)
            elif bs & curses.BUTTON1_PRESSED:
                i = t.top + y - t.HEAD
                if 0 <= i < len(t.rows):
                    t.sel = i
                    p = t.current()
                    if os.path.isdir(p):
                        t.toggle(p)
                    else:
                        open_file(p)
        if t.sel != before:
            moved_at = now
        # follow after the cursor has rested a moment, not on every step
        if t.rows and now - moved_at > 0.25 and t.where() != sent:
            if follow(t.where()):
                sent = t.where()


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'tree':
        signal.signal(signal.SIGINT, signal.SIG_IGN)   # ctrl-c never ends the tree
        try:
            curses.wrapper(run_tree, sys.argv[2] if len(sys.argv) > 2 else os.getcwd())
        except KeyboardInterrupt:
            pass
    elif cmd == 'home':
        print(load(sys.argv[2])[2])
    elif cmd == 'key':
        key(sys.argv[2])
    elif cmd == 'layout':
        layout()
    elif cmd == 'viewer':
        viewer(os.path.abspath(sys.argv[2]))
    else:
        print(__doc__)


if __name__ == '__main__':
    main()
