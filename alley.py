#!/usr/bin/env python3
"""Alley (Alley Kitty): an IDE in one kitty window, all of it Alley's nvim: on
the left the tree over a terminal, beside them the open file, then AI panes
(claude by default), three side by side, more in rows under them. It runs on
any python 3, kitty's own built-in one included, with nothing but the
standard library; it needs kitty and Alley's nvim (make install).

  alley [TARGET]         open Alley on TARGET: a folder, a workspace file, or
                         any other file (its repository, the file open), as
                         it was left; default the session open last, else
                         the current folder. docs/workspace.md

Its own commands, run by its nvim:

  alley --editor TARGET [FILE] Alley's nvim, the whole window (editor/panes.lua)
  alley --shell                the user's shell with Alley's prompt
  alley --ai SID               ALLEY_AI, in the AI pane's conversation SID
  alley --open FILE            FILE in the editor (an image too: drawn by kitty)
"""
import fcntl
import glob
import hashlib
import json
import os
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import termios
import uuid

KITTY_MIN = (0, 42)     # the oldest kitty Alley is made and tested on
NVIM_MIN = (0, 12)      # Alley's nvim (editor/): the oldest it is made for
ME = os.path.abspath(__file__)
HERE = os.path.dirname(ME)


def me(*args):
    """A command running alley.py again, through the launcher `alley`, which
    finds a python (kitty's own when there is no other)."""
    return [os.path.join(HERE, 'alley'), *args]


# ---------------------------------------------------------------- the panes' programs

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


# ---------------------------------------------------------------- the editor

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


def nvim_sock():
    """Where Alley's nvim listens: named by kitty's pid (open_alley), which
    every process kitty starts is told in ALLEY_NVIM."""
    return os.environ.get('ALLEY_NVIM') or os.path.join(tempfile.gettempdir(), 'alley.nvim')


def open_file(path, line=None):
    """alley --open: path in the editor, at line if given (alley_edit,
    editor/alley.lua). An image too: kitty draws it there."""
    nvim_remote('--remote-expr', f'v:lua.alley_edit({vim_string(path)}, {int(line or 0)})')


def kitten():
    """kitty's kitten, beside kitty: it draws images (icat), for the editor."""
    k = os.path.join(os.path.dirname(os.path.realpath(os.path.expanduser(kitty_exe()))), 'kitten')
    return k if os.access(k, os.X_OK) else shutil.which('kitten') or 'kitten'


def run_editor(target, first=None):
    """alley --editor: become Alley's nvim, the whole window, in the tree's
    folder, told the session to bring back (ALLEY_RESTORE) and where to save
    it (ALLEY_SESSION), the cell's size for images, and where the workspace's
    folders are. The window's loop starts it again when it ends."""
    root, folders = workspace_root(target)
    saved = load_session(target)
    saved['first'] = first
    os.chdir(workspace_tree(target) if folders else root)   # the tree's folder: nvim's
    os.environ.update(
        ALLEY_FOLDERS='\n'.join(folders),
        ALLEY_HOME=load(target)[2],         # where the terminal and AI panes start
        ALLEY_ROOT=root,                    # where the finder and the search look
        ALLEY_KITTEN=kitten(),              # images, drawn by kitty in the editor
        ALLEY_CELL=measure_cell() or '',    # their size in cells
        ALLEY_RESTORE=json.dumps(saved),
        ALLEY_SESSION=session_file(target),
        NVIM_APPNAME='alley-nvim')          # the user's own nvim kept out
    nvim = alleys_nvim()
    os.execv(nvim, [nvim, '--listen', nvim_sock(), '-u', EDITOR_INIT])


def measure_cell():
    """The cell in pixels, WxH, from this window's terminal."""
    try:
        rows, cols, xp, yp = struct.unpack('HHHH', fcntl.ioctl(
            sys.stdout.fileno(), termios.TIOCGWINSZ, b'\0' * 8))
    except OSError:
        return None
    return f'{xp // cols}x{yp // rows}' if cols and rows and xp and yp else None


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


def load_session(target):
    """target's session as its nvim saved it (editor/panes.lua), with only
    what still exists, and nothing else trusted: {'ai': [{'cwd', 'sid'}], 'files': [path]},
    all empty if none was saved."""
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
    return {'ai': [{'cwd': folder(p.get('cwd')), 'sid': sid(p.get('sid'))}
                   for p in raw.get('ai') or [] if isinstance(p, dict)],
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


# ---------------------------------------------------------------- opening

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
    """Open target (docs/workspace.md): become kitty, its one window running
    Alley's nvim (run_editor), again should it end. The shell that ran alley
    gets its prompt back at once, unless ALLEY_DEBUG is set."""
    target = os.path.realpath(os.path.expanduser(target))
    if not os.path.exists(target):
        sys.exit(f'alley: {target}: no such file or folder')
    first = None                            # a file to open, in front
    if os.path.isfile(target) and workspace(target) is None:
        first, target = target, repo_top(os.path.dirname(target))
    _, _, home = load(target)
    kitty = os.path.expanduser(kitty_exe())
    if not shutil.which(kitty):
        sys.exit('alley: kitty not found (make install gets it)')
    version = kitty_version(kitty)
    if version and version < KITTY_MIN:
        sys.exit(f'alley: {kitty} is kitty {version[0]}.{version[1]}; Alley needs '
                 f'{KITTY_MIN[0]}.{KITTY_MIN[1]} or later (make install gets it)')
    nvim = alleys_nvim()
    version = nvim and nvim_version(nvim)
    if not version or version < NVIM_MIN:
        sys.exit(f'alley: Alley needs nvim {NVIM_MIN[0]}.{NVIM_MIN[1]} or later (make install gets it)')
    if not os.environ.get('ALLEY_DEBUG'):
        # like any app: the prompt back at once, and kitty's log (notes on
        # codes the programs send) kept out of that shell
        if os.fork():
            os._exit(0)
        os.setsid()
        fd = os.open(os.devnull, os.O_RDWR)
        for i in (0, 1, 2):
            os.dup2(fd, i)
    remember(target)
    os.environ.setdefault('ALLEY_AI', 'claude')
    os.environ['ALLEY_DIR'] = HERE          # nvim finds us by it
    os.environ['ALLEY_TARGET'] = target
    # exec keeps our pid, so kitty's will be this one: nvim's socket's name
    os.environ['ALLEY_NVIM'] = os.path.join(tempfile.gettempdir(), f'alley-{os.getpid()}.nvim')
    conf = user_kitty_conf()
    # kitty takes its icon from its config folder: for Alley's window,
    # Alley's (icon/), the user's kitty.conf named all the same; the shells
    # in it get the user's own folder back (env), so a kitty run there is
    # the user's. On Linux its own class, which make install's desktop entry
    # gives the icon, for desktops that take icons from there (GNOME)
    mine = os.environ.get('KITTY_CONFIG_DIRECTORY')
    os.environ['KITTY_CONFIG_DIRECTORY'] = os.path.join(HERE, 'icon')
    q = shlex.quote
    edit = ' '.join(q(x) for x in me('--editor', target, *([first] if first else [])))
    os.execv(kitty, [kitty] + (['--config', conf] if conf else []) + [
        '--config', os.path.join(HERE, 'kitty.conf'),
        '-o', f'env=KITTY_CONFIG_DIRECTORY={mine}' if mine else 'env=KITTY_CONFIG_DIRECTORY',
        *(['--class', 'alley'] if sys.platform.startswith('linux') else []),
        '--title', 'Alley', '--start-as', os.environ.get('ALLEY_START_AS') or 'maximized',
        '--directory', home, 'sh', '-c', f'while :; do {edit}; sleep 1; done'])


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == '--editor':
        run_editor(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
    elif cmd == '--shell':
        shell()
    elif cmd == '--ai':
        ai(sys.argv[2])
    elif cmd == '--open':
        open_file(os.path.abspath(sys.argv[2]))
    elif cmd in ('-h', '--help'):
        print(__doc__)
    else:
        open_alley(cmd or last_target() or os.getcwd())


if __name__ == '__main__':
    main()
