"""Alley's logic, without kitty: targets, workspace files, the tree, keys, layout plans."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import alley  # noqa: E402


def write(path, text=''):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as fh:
        fh.write(text)
    return path


class Folder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = os.path.realpath(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def p(self, *parts):
        return os.path.join(self.d, *parts)


class Workspace(Folder):
    def test_vs_code_file_with_comments_and_trailing_commas(self):
        f = write(self.p('w.json'), '{\n  // mine\n  "folders": [\n    {"path": "a"},\n  ],\n}\n')
        self.assertEqual(alley.workspace(f), {'folders': [{'path': 'a'}]})

    def test_not_a_workspace(self):
        for text in ('{"name": "x", "folders": "no"}', '[1, 2]', '{"folders": [', 'x', ''):
            self.assertIsNone(alley.workspace(write(self.p('f.json'), text)), text)

    def test_missing_file_is_not_a_workspace(self):
        self.assertIsNone(alley.workspace(self.p('none.json')))

    def test_load_paths_names_and_skips(self):
        os.makedirs(self.p('a'))
        f = write(self.p('sub', 'w.code-workspace'), json.dumps({'folders': [
            {'name': 'A', 'path': '../a'}, {'path': '/abs/b'}, {'path': '~/c'},
            {'uri': 'vscode-remote://x'}, 'junk']}))
        title, folders, home = alley.load(f)
        self.assertEqual(title, 'w')
        self.assertEqual(folders, [('A', self.p('a')), ('b', '/abs/b'),
                                   ('c', os.path.expanduser('~/c'))])
        self.assertEqual(home, self.p('a'))

    def test_load_empty_workspace_starts_in_its_folder(self):
        f = write(self.p('w.json'), '{"folders": []}')
        self.assertEqual(alley.load(f), ('w', [], self.d))

    def test_load_folder(self):
        self.assertEqual(alley.load(self.d), (os.path.basename(self.d) + '/', None, self.d))

    def test_workspace_root_holds_its_folders(self):
        f = write(self.p('w.json'), '{"folders": [{"path": "one"}, {"path": "deep/two"}]}')
        self.assertEqual(alley.workspace_root(f), (self.d, [self.p('one'), self.p('deep', 'two')]))
        f = write(self.p('w.json'), '{"folders": [{"path": "deep/two"}]}')
        self.assertEqual(alley.workspace_root(f), (self.p('deep', 'two'), [self.p('deep', 'two')]))

    def test_workspace_root_of_a_folder_or_no_folders_is_where_the_panes_start(self):
        self.assertEqual(alley.workspace_root(self.d), (self.d, []))
        self.assertEqual(alley.workspace_root(write(self.p('w.json'), '{"folders": []}')), (self.d, []))

    def test_one_folder_written_two_ways_is_one(self):
        os.makedirs(self.p('real', 'one'))
        os.makedirs(self.p('real', 'two'))
        os.symlink('real', self.p('alias'))
        f = write(self.p('real', 'w.json'), '{"folders": [{"path": "one"}, {"path": "../alias/two"}]}')
        self.assertEqual(alley.workspace_root(f)[0], self.p('real'))   # not the folder above both

    def test_workspace_tree_its_name_and_links_to_its_folders(self):
        os.makedirs(self.p('one'))
        os.makedirs(self.p('two'))
        f = write(self.p('my work.json'), '{"folders": [{"name": "Game", "path": "one"}, {"path": "two"},'
                                          ' {"name": "a/b", "path": "two"}, {"name": "Game", "path": "two"}]}')
        with mock.patch.dict(os.environ, XDG_STATE_HOME=self.p('state')):
            tree = alley.workspace_tree(f)
            again = alley.workspace_tree(f)
        self.assertEqual(os.path.basename(tree), 'my work')
        self.assertEqual(sorted(os.listdir(tree)), ['Game', 'Game 2', 'a-b', 'two'])
        self.assertEqual(os.readlink(os.path.join(tree, 'Game')), self.p('one'))
        self.assertEqual(again, tree)                                  # made afresh: the same
        self.assertTrue(os.path.isdir(self.p('one')))                  # and what they lead to untouched


class RepoTop(Folder):
    def test_nearest_git_folder_or_worktree_file(self):
        os.makedirs(self.p('r', '.git'))
        write(self.p('r', 'wt', '.git'), 'gitdir: x')
        os.makedirs(self.p('r', 'src', 'deep'))
        os.makedirs(self.p('r', 'wt', 'src'))
        self.assertEqual(alley.repo_top(self.p('r', 'src', 'deep')), self.p('r'))
        self.assertEqual(alley.repo_top(self.p('r', 'wt', 'src')), self.p('r', 'wt'))

    def test_outside_any_repo(self):
        os.makedirs(self.p('plain', 'x'))
        if alley.repo_top(self.d) == self.d:     # no repo above the temp folder
            self.assertEqual(alley.repo_top(self.p('plain', 'x')), self.p('plain', 'x'))


class Session(Folder):
    def setUp(self):
        super().setUp()
        self.env = dict(os.environ)
        os.environ['XDG_STATE_HOME'] = self.p('state')
        os.environ['CLAUDE_CONFIG_DIR'] = self.p('claude')

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)
        super().tearDown()

    SID = '0b5f2a64-3c1d-4e8a-9f27-6d1c0e9a4b13'

    def test_saved_and_loaded_with_only_what_still_exists(self):
        os.makedirs(self.p('repo', 'src'))
        f = write(self.p('repo', 'a.txt'))
        alley.save_session(self.p('repo'), {
            'ai': [{'cwd': self.p('repo'), 'sid': self.SID, 'name': 'Lead', 'column': 1},
                   {'cwd': self.p('gone'), 'sid': 'junk', 'name': 7, 'column': 'x'}],
            'terms': [self.p('repo', 'src'), self.p('gone')],
            'files': [f, self.p('gone.txt')]})
        self.assertEqual(alley.load_session(self.p('repo')), {
            'ai': [{'cwd': self.p('repo'), 'sid': self.SID, 'name': 'Lead', 'column': 1},
                   {'cwd': None, 'sid': None, 'name': None, 'column': None}],
            'terms': [self.p('repo', 'src'), None],
            'files': [f]})

    def test_a_workspaces_ai_panes_the_first_time(self):
        os.makedirs(self.p('proj'))
        other = '7c9e6679-7425-40de-944b-e07fc1f90ae7'
        w = write(self.p('work.json'), json.dumps({'folders': [{'path': 'proj'}], 'ai': [
            {'name': 'Lead', 'resume': self.SID}, {'name': ' W1\n', 'resume': other},
            {'name': 'W2', 'resume': self.SID}, {'resume': 'not an id'}, 'junk', {}]}))
        self.assertEqual(alley.opening(w)['ai'], [
            {'cwd': self.p('proj'), 'sid': self.SID, 'name': 'Lead', 'column': None},
            {'cwd': self.p('proj'), 'sid': other, 'name': 'W1', 'column': None},
            {'cwd': self.p('proj'), 'sid': None, 'name': 'W2', 'column': None},   # an id taken: a new one
            {'cwd': self.p('proj'), 'sid': None, 'name': None, 'column': None},
            {'cwd': self.p('proj'), 'sid': None, 'name': None, 'column': None}])
        saved = [{'cwd': self.p('proj'), 'sid': other, 'name': 'W1', 'column': 1}]
        alley.save_session(w, {'ai': saved, 'terms': [], 'files': []})
        self.assertEqual(alley.opening(w)['ai'], saved)             # after: as saved
        self.assertEqual(alley.opening(self.d)['ai'], [])           # a folder has none
        for ai in ('none', {'name': 'x'}):
            write(w, json.dumps({'folders': [], 'ai': ai}))
            self.assertEqual(alley.workspace_ai(w), [])

    def test_ai_panes_open_column_by_column(self):
        names = lambda panes: [(p['name'], p['column']) for p in panes]
        # as a workspace may say: the W's in the last column, the rest a column each
        panes = [{'name': n, 'column': c} for n, c in
                 (('W1', 9), ('Lead', 1), ('W2', 9), ('Tools', 2), ('W3', 9), ('Docs', 3), ('X', None))]
        self.assertEqual(names(alley.arranged(panes)), [
            ('Lead', 1), ('Tools', 2), ('Docs', 3), ('W1', 4),       # each column's first
            ('W2', 4), ('W3', 4), ('X', None)])                         # then the rest
        plain = [{'name': n} for n in 'abc']
        self.assertEqual(names(alley.arranged(plain)), [('a', None), ('b', None), ('c', None)])

    def test_ai_panes_still_to_open_by_their_conversation(self):
        a, b, c = (str(alley.uuid.uuid4()) for _ in range(3))
        opened = lambda *sids: [{'user_vars': {'sid': x}} for x in sids]
        panes = [{'sid': a}, {'sid': b}, {'sid': c}]
        self.assertEqual(alley.still_to_open(panes, opened(a)), [{'sid': b}, {'sid': c}])
        # the session changed between the first pane's opening and the rest's:
        # b first now; still each once, none left out
        self.assertEqual(alley.still_to_open([{'sid': b}, {'sid': a}, {'sid': c}], opened(a)),
                         [{'sid': b}, {'sid': c}])
        # without conversations (a new session's), by count
        self.assertEqual(alley.still_to_open([{}, {'name': 'x'}], opened(a)), [{'name': 'x'}])
        self.assertEqual(alley.still_to_open([{}], opened(a)), [])

    def test_an_ai_pane_named_is_titled_by_it(self):
        launch = alley.new_pane('ai', (2, True), self.d, self.SID, 'Lead')
        self.assertEqual((launch['window_title'], launch['var']), ('Lead', ['role=ai', f'sid={self.SID}', 'name=Lead']))
        self.assertNotIn('window_title', alley.new_pane('ai', (2, True), self.d, self.SID))

    def test_nothing_saved_is_an_empty_session(self):
        empty = {'ai': [], 'terms': [], 'files': []}
        self.assertEqual(alley.load_session(self.d), empty)
        write(alley.session_file(self.d), 'not json')
        self.assertEqual(alley.load_session(self.d), empty)

    def test_bare_alley_reopens_the_last_session_while_it_exists(self):
        self.assertIsNone(alley.last_target())
        os.makedirs(self.p('repo'))
        alley.remember(self.p('repo'))
        self.assertEqual(alley.last_target(), self.p('repo'))
        os.rmdir(self.p('repo'))
        self.assertIsNone(alley.last_target())

    def test_claude_keeps_one_conversation_for_each_pane(self):
        self.assertEqual(alley.ai_command('claude', self.SID), f'claude --session-id {self.SID}')
        write(self.p('claude', 'projects', '-somewhere', self.SID + '.jsonl'))
        self.assertEqual(alley.ai_command('claude', self.SID), f'claude --resume {self.SID}')
        self.assertEqual(alley.ai_command('/opt/bin/claude --model x', self.SID),
                         f'/opt/bin/claude --model x --resume {self.SID}')

    def test_any_other_ai_and_a_bad_id_run_as_they_are(self):
        self.assertEqual(alley.ai_command('sh', self.SID), 'sh')
        self.assertEqual(alley.ai_command('claude', 'x; rm -rf ~'), 'claude')


class KittyVersion(Folder):
    def test_kitty_version_read_from_it(self):
        fake = write(self.p('kitty'), '#!/bin/sh\necho "kitty 0.51.1 created by Kovid Goyal"\n')
        os.chmod(fake, 0o755)
        self.assertEqual(alley.kitty_version(fake), (0, 51))
        self.assertIsNone(alley.kitty_version(self.p('none')))


def nvim_version():
    """(major, minor, patch) of Alley's nvim, None without one."""
    exe = alley.alleys_nvim()
    out = subprocess.run([exe, '--version'], capture_output=True, text=True).stdout if exe else ''
    m = re.match(r'NVIM v(\d+)\.(\d+)\.(\d+)', out)
    return tuple(map(int, m.groups())) if m else None


NVIM = nvim_version()
SERVERS = NVIM and NVIM >= (0, 11, 3)          # language servers: vim.lsp.config


class Editor(unittest.TestCase):
    def setUp(self):
        self.env = dict(os.environ)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)

    def headless(self, path, more=(), args=()):
        """Alley's nvim on path (and more), headless, as the editor pane runs
        it (its socket aside), with args before the files."""
        cmd = alley.editor_command([path, *more])
        i = cmd.index('--listen')
        del cmd[i:i + 2]
        files = 1 + len(more)
        return cmd[:-files] + ['--headless'] + list(args) + cmd[-files:]

    def test_alleys_nvim_its_own_config_on_its_socket(self):
        self.assertEqual(alley.editor_command(['/a.py', '/b.py'], 12),
                         ['env', 'NVIM_APPNAME=alley-nvim', alley.alleys_nvim() or 'nvim', '--listen',
                          alley.nvim_sock(), '-u', alley.EDITOR_INIT, '+12', '/a.py', '/b.py'])

    @unittest.skipUnless(NVIM, 'needs nvim')
    def test_the_users_own_nvim_config_stays_out(self):
        with tempfile.TemporaryDirectory() as d:
            # a config of the user's, as a distribution's: its own colours
            write(os.path.join(d, 'config', 'nvim', 'init.lua'), 'vim.cmd("colorscheme blue")\n')
            os.environ['XDG_CONFIG_HOME'] = os.path.join(d, 'config')
            lua = 'io.stdout:write(tostring(vim.api.nvim_get_hl(0, {name = "Statement", link = false}).fg))'
            r = subprocess.run(self.headless(os.path.join(alley.HERE, 'alley.py'), args=['+lua ' + lua, '+qa']),
                               capture_output=True, text=True, timeout=30)
            self.assertEqual(r.stdout.strip(), str(0xbe95ff))       # Alley's colours, not blue

    VENV_SERVER = os.path.join(os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share'),
                               'alley', 'venv', 'bin', 'jedi-language-server')

    @unittest.skipUnless(SERVERS and (shutil.which('jedi-language-server') or os.path.exists(VENV_SERVER)),
                         'needs nvim 0.11.3 and jedi-language-server (make install)')
    def test_nvim_goes_to_a_python_definition(self):
        with tempfile.TemporaryDirectory() as d:
            write(os.path.join(d, 'a.py'), 'def plan():\n    return 1\n')
            b = write(os.path.join(d, 'b.py'), 'from a import plan\n\nplan()\n')
            os.makedirs(os.path.join(d, '.git'))
            probe = write(os.path.join(d, 'probe.lua'), """
vim.wait(20000, function() return #(vim.lsp.get_clients or vim.lsp.get_active_clients)({ bufnr = 0 }) > 0 end)
vim.api.nvim_win_set_cursor(0, { 3, 0 })
local res = vim.lsp.buf_request_sync(0, 'textDocument/definition', vim.lsp.util.make_position_params(), 20000)
for _, r in pairs(res or {}) do
  local loc = r.result and (r.result[1] or r.result)
  if loc and (loc.uri or loc.targetUri) then
    io.stdout:write(vim.fn.fnamemodify(vim.uri_to_fname(loc.uri or loc.targetUri), ':t') .. ':'
                    .. ((loc.range or loc.targetSelectionRange).start.line + 1))
  end
end
io.stdout:write(' ' .. tostring(vim.bo.tagfunc == 'v:lua.vim.lsp.tagfunc'))   -- ctrl+click, a tag jump
""")
            r = subprocess.run(self.headless(b, args=['-c', 'luafile ' + probe, '-c', 'qa!']),
                               capture_output=True, text=True, timeout=90, cwd=d)
            self.assertEqual(r.stdout.strip(), 'a.py:1 true')       # there, and ctrl+click goes

    @unittest.skipUnless(NVIM, 'needs nvim')
    def test_nvim_shows_the_open_files_as_tabs(self):
        with tempfile.TemporaryDirectory() as d:
            files = [write(os.path.join(d, *p), 'x\n') for p in (('main.py',), ('x', '__init__.py'), ('y', '__init__.py'))]
            probe = write(os.path.join(d, 'probe.lua'), """
if not MiniTabline then io.stdout:write('no mini.tabline') return end
local function bar() return vim.api.nvim_eval_statusline(vim.o.tabline, { use_tabline = true }).str end
local out = { bar() }
vim.api.nvim_buf_set_lines(0, 0, 0, false, { 'changed' })
out[#out + 1] = bar()
local bufs = vim.tbl_filter(function(b) return vim.bo[b].buflisted end, vim.api.nvim_list_bufs())
vim.fn.MiniTablineSwitchBuffer(bufs[2], 1, 'l', '')
out[#out + 1] = vim.fn.expand('%:h:t') .. '/' .. vim.fn.expand('%:t')
_G.alley_tab_close(bufs[3])
out[#out + 1] = bar()
io.stdout:write(table.concat(out, '|'))
""")
            r = subprocess.run(self.headless(files[0], files[1:], ['-c', 'luafile ' + probe, '-c', 'qa!']),
                               capture_output=True, text=True, timeout=60)
            if r.stdout == 'no mini.tabline':
                self.skipTest("Alley's nvim plugins not installed (make install)")
            py = '\U000f0320'                  # mini.icons' Python icon
            self.assertEqual(r.stdout.split('|'), [
                f' {py} main.py  {py} x/__init__.py  {py} y/__init__.py ',     # same names: their folders
                f' {py} main.py ●  {py} x/__init__.py  {py} y/__init__.py ',   # ● changes not saved
                'x/__init__.py',                                               # a click on a tab
                f' {py} main.py ●  {py} __init__.py '])                        # the close key on one

    @unittest.skipUnless(NVIM and shutil.which('git'), 'needs nvim and git')
    def test_nvim_shows_a_files_changes_against_git(self):
        with tempfile.TemporaryDirectory() as d:
            f = write(os.path.join(d, 'f.txt'), 'one\ntwo\nthree\n')
            for args in (['init', '-q'], ['add', 'f.txt'],
                         ['-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false',
                          'commit', '-qm', 'x']):
                subprocess.run([shutil.which('git'), '-C', d, *args], check=True, capture_output=True)
            write(f, 'one\nTWO\nthree\nfour\n')
            probe = write(os.path.join(d, 'probe.lua'), """
if not MiniDiff then io.stdout:write('no mini.diff') return end
vim.wait(5000, function() local b = MiniDiff.get_buf_data(0); return b and b.hunks and #b.hunks > 0 end)
local kinds = vim.tbl_map(function(h) return h.type end, MiniDiff.get_buf_data(0).hunks)
MiniDiff.toggle_overlay(0)
io.stdout:write(table.concat(kinds, ',') .. ' ' .. tostring(MiniDiff.get_buf_data(0).overlay)
  .. ' ' .. tostring(vim.fn.exists(':Git') == 2))
""")
            r = subprocess.run(self.headless(f, args=['-c', 'luafile ' + probe, '-c', 'qa!']),
                               capture_output=True, text=True, timeout=60, cwd=d)
            if r.stdout.strip() == 'no mini.diff':
                self.skipTest("Alley's nvim plugins not installed (make install)")
            self.assertEqual(r.stdout.strip(), 'change,add true true')   # its changes, shown inline, :Git

    @unittest.skipUnless(NVIM, 'needs nvim')
    def test_space_g_keys_are_named_for_the_menu(self):
        probe = write(os.path.join(tempfile.mkdtemp(), 'probe.lua'), """
if not MiniClue then io.stdout:write('no mini.clue') return end
local names = {}
for _, k in ipairs({ 'd', 'b', 'l', 'h', 'p', 's' }) do
  names[#names + 1] = k .. '=' .. (vim.fn.maparg('<Space>g' .. k, 'n', false, true).desc or '?')
end
io.stdout:write(table.concat(names, '|'))
""")
        r = subprocess.run(self.headless(os.path.join(alley.HERE, 'alley.py'), args=['-c', 'luafile ' + probe, '-c', 'qa!']),
                           capture_output=True, text=True, timeout=60)
        if r.stdout.strip() == 'no mini.clue':
            self.skipTest("Alley's nvim plugins not installed (make install)")
        self.assertEqual(r.stdout.strip().split('|'), [
            'd=changes, shown inline', 'b=who wrote each line', "l=this line's history",
            "h=this file's history", 'p=this file, one commit ago', 's=the commit under the cursor'])

    def test_install_and_nvim_look_for_the_server_in_one_place(self):
        for f in ('install.sh', 'Makefile', 'editor/alley.lua'):
            with open(os.path.join(alley.HERE, f)) as fh:
                self.assertIn('alley/venv', fh.read(), f)


class Prompt(Folder):
    def prompt(self, d):
        """The bash prompt Alley's terminals show in folder d, its colours as ^[."""
        rc = os.path.join(os.path.dirname(alley.ME), 'shell', 'bashrc')
        script = 'cd "$1"; __alley_prompt; printf "%s\\n" "${PS1@P}"'
        r = subprocess.run(['bash', '--rcfile', rc, '-i', '-c', script, '_', d],
                           capture_output=True, text=True, timeout=20,
                           env=dict(os.environ, HOME=self.d))   # the user's own .bashrc kept out
        last = r.stdout.strip().splitlines()[-1]           # after any notes /etc/bash.bashrc prints
        return last.replace('\x01', '').replace('\x02', '')

    def test_repo_name_in_cyan_branch_in_white(self):
        os.makedirs(self.p('my repo', 'src'))
        subprocess.run(['git', 'init', '-q', '-b', 'work', self.p('my repo')], check=True)
        self.assertEqual(self.prompt(self.p('my repo', 'src')),
                         '\x1b[36mmy repo\x1b[0m \x1b[97m(work)\x1b[0m $')

    def test_outside_a_repo_the_folder_name(self):
        os.makedirs(self.p('plain'))
        if alley.repo_top(self.p('plain')) == self.p('plain'):
            self.assertEqual(self.prompt(self.p('plain')), '\x1b[36mplain\x1b[0m $')

    def test_a_folder_name_is_shown_never_run(self):
        os.makedirs(self.p('$(echo PWNED)'))
        self.assertIn('$(echo PWNED)', self.prompt(self.p('$(echo PWNED)')))

    def aliases(self):
        rc = os.path.join(os.path.dirname(alley.ME), 'shell', 'bashrc')
        r = subprocess.run(['bash', '--rcfile', rc, '-i', '-c', 'alias gst groh'],
                           capture_output=True, text=True, timeout=20, env=dict(os.environ, HOME=self.d))
        return r.stdout.strip().splitlines()[-2:]

    def test_git_short_forms(self):
        self.assertEqual(self.aliases(), ["alias gst='git status'", "alias groh='git reset --hard @{u}'"])

    def test_the_users_own_short_forms_kept(self):
        write(self.p('.bashrc'), "alias gst='git status -sb'\n")
        self.assertEqual(self.aliases()[0], "alias gst='git status -sb'")


# ------------------------------------------------------------- layout plans

CELL = (9, 18)


def win(i, role, cols, lines):
    return {'id': i, 'user_vars': {'role': role}, 'columns': cols, 'lines': lines}


def state(pairs, wins):
    ids = iter(range(1, 100))

    def number(n):
        if isinstance(n, dict):
            return {**n, 'pair': next(ids), 'one': number(n['one']), 'two': number(n['two'])}
        return n
    return {'wins': {w['id']: w for w in wins}, 'pairs': number(pairs),
            'layout': 'splits', 'cell': CELL}


def split(h, bias, one, two):
    return {'h': h, 'bias': bias, 'one': one, 'two': two}


def chain(ids):
    """Panes side by side as key() builds them, each new one after the last:
    a | (b | (c ...))."""
    return ids[0] if len(ids) == 1 else split(True, 0.5, ids[0], chain(ids[1:]))


def apply(st, cmds, extent):
    """kitty's arithmetic: a resize of window w moves the split _moved_by finds,
    by (cell + 1 px) of the whole window per step, the sign by w's side."""
    pairs = {}

    def walk(n):
        if isinstance(n, dict):
            pairs[n['pair']] = n
            walk(n['one'])
            walk(n['two'])
    walk(st['pairs'])
    for cmd, p in cmds:
        h = p['axis'] == 'horizontal'
        w = int(p['match'][3:])
        n = pairs[alley._moved_by(st['pairs'], w, h)]
        side = 1 if w in alley.leaves(n['one']) else -1
        step = (CELL[0] + 1) / extent[0] if h else (CELL[1] + 1) / extent[1]
        n['bias'] = max(0.1, min(0.9, n['bias'] + side * p['increment'] * step))


class Plan(unittest.TestCase):
    def base(self, ai=1):
        """(editor over terminal) | AI row, at the sizes kitty gives at first."""
        wins = [win(1, 'editor', 106, 26), win(3, 'term', 106, 26), win(2, 'ai', 106, 53)]
        ids = [2] + [10 + i for i in range(ai - 1)]
        wins += [win(i, 'ai', 50, 53) for i in ids[1:]]
        return state(split(True, 0.5, split(False, 0.5, 1, 3), chain(ids)), wins)

    def grow(self, st, new, k='ai', column=None):
        """st with a pane of kind k, window id new, opened where it goes."""
        beside, h = alley.where(st, k, column)
        st = alley.foresee_split(st, beside, k, h)
        st['wins'][new] = {**st['wins'].pop(-1), 'id': new}

        def name(n):
            if isinstance(n, dict):
                return {**n, 'pair': n.get('pair', 100 + new), 'one': name(n['one']), 'two': name(n['two'])}
            return new if n == -1 else n
        st['pairs'] = name(st['pairs'])
        return st

    def check(self, st, wide=False):
        ext = alley.extent(st)
        apply(st, alley.plan(st, wide=wide), ext)
        return st['pairs'], ext[0] / CELL[0]

    def test_editor_narrow_the_tree_alone_the_terminal_under_it(self):
        root, W = self.check(self.base())
        self.assertAlmostEqual(root['bias'] * W, alley.TREE_COLS, delta=1.5)
        self.assertAlmostEqual(root['one']['bias'], 1 - alley.FOLLOW_SHARE, delta=0.03)

    def test_terminals_go_under_the_editor(self):
        st = self.base()
        self.assertEqual(alley.where(st, 'term'), (3, False))
        st = self.grow(st, 30, 'term')
        self.assertEqual(alley.leaves(st['pairs']['one']), [1, 3, 30])
        alone = state(split(True, 0.5, 1, 2), [win(1, 'editor', 106, 53), win(2, 'ai', 106, 53)])
        self.assertEqual(alley.where(alone, 'term'), (1, False))  # the first, under the editor

    def test_a_file_as_wide_as_a_column_of_ai_panes(self):
        for ai in (1, 3):
            root, W = self.check(self.base(ai=ai), wide=True)
            column = (W - alley.TREE_COLS) / (ai + 1)
            self.assertAlmostEqual(root['bias'] * W, alley.TREE_COLS + column, delta=1.5)

    def test_ai_panes_share_equally(self):
        root, _ = self.check(self.base(ai=3))
        row = root['two']                               # a | (b | c)
        self.assertAlmostEqual(row['bias'], 1 / 3, delta=0.02)
        self.assertAlmostEqual(row['two']['bias'], 1 / 2, delta=0.02)

    def test_planned_twice_moves_nothing(self):
        st = self.base(ai=2)
        ext = alley.extent(st)
        apply(st, alley.plan(st, wide=True), ext)
        self.assertEqual(alley.plan(st, ext, wide=True), [])

    def test_foresee_split_and_close(self):
        st = self.base()
        after = alley.foresee_split(st, 2, 'ai')
        self.assertEqual(after['pairs']['two']['two'], -1)
        back = alley.foresee_close(after, -1)
        self.assertEqual(back['pairs']['two'], 2)

    def test_ai_panes_side_by_side_to_three_then_under_them(self):
        st = self.base()
        for new in range(20, 26):                       # the 2nd to the 7th
            st = self.grow(st, new)
        self.assertEqual(alley.ai_columns(st['pairs']['two']), [[2, 22, 25], [20, 23], [21, 24]])

    def test_ai_panes_in_the_columns_they_are_given(self):
        st = self.base()                                # 2: the first, column 1
        for new, col in ((20, 2), (21, 3), (22, 4), (23, 4), (24, 4), (25, 4)):
            st = self.grow(st, new, column=col)
        self.assertEqual(alley.ai_columns(st['pairs']['two']), [[2], [20], [21], [22, 23, 24, 25]])
        ext = alley.extent(st)
        apply(st, alley.plan(st), ext)
        row = st['pairs']['two']                        # 2 | (20 | (21 | (22 over 23 over ...)))
        self.assertAlmostEqual(row['bias'], 1 / 4, delta=0.02)
        self.assertAlmostEqual(row['two']['two']['two']['bias'], 1 / 4, delta=0.03)

    def test_ai_columns_even_out_rows_and_widths(self):
        st = self.base()
        for new in range(20, 24):                       # five: two rows
            st = self.grow(st, new)
        ext = alley.extent(st)
        apply(st, alley.plan(st), ext)
        row = st['pairs']['two']                        # (2 over 22) | ((20 over 23) | 21)
        self.assertAlmostEqual(row['bias'], 1 / 3, delta=0.02)
        self.assertAlmostEqual(row['one']['bias'], 1 / 2, delta=0.03)

    def test_the_same_window_after_a_layout_not_after_its_change(self):
        st = self.base(ai=2)
        before = alley.window(st)
        apply(st, alley.plan(st, wide=True), alley.extent(st))
        self.assertTrue(alley.same_window(before, alley.window(st)))     # its own layout
        wider = self.base(ai=2)
        for w in wider['wins'].values():
            w['columns'] += 20
        self.assertFalse(alley.same_window(before, alley.window(wider)))  # the window's change
        self.assertFalse(alley.same_window(before, alley.window(self.base(ai=3))))  # another pane
        dragged = self.base(ai=2)
        ai = [w for w in dragged['wins'].values() if w['user_vars']['role'] == 'ai']
        ai[0]['columns'] += 15
        ai[1]['columns'] -= 15
        self.assertTrue(alley.same_window(before, alley.window(dragged)))   # a border moved by hand

    def test_close_plans_only_through_splits_that_survive(self):
        st = self.base(ai=3)
        after = alley.foresee_close(st, 10)
        for _, p in alley.plan(after, alley.extent(st), also=st):
            w, h = int(p['match'][3:]), p['axis'] == 'horizontal'
            self.assertEqual(alley._moved_by(st['pairs'], w, h), alley._moved_by(after['pairs'], w, h))


if __name__ == '__main__':
    unittest.main()
