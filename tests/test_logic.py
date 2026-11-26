"""Alley's logic, without kitty: targets, workspace files, the tree, keys, layout plans."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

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


class TreeRules(Folder):
    def make(self):
        os.makedirs(self.p('repo', '.git'))
        write(self.p('repo', 'README'))
        write(self.p('repo', 'src', 'main.c'))
        write(self.p('repo', '.hidden'))
        os.makedirs(self.p('repo', 'node_modules'))
        write(self.p('loose.txt'))

    def names(self, t, depth=None):
        return [os.path.basename(p) for p, d in t.rows if depth is None or d == depth]

    def test_folder_of_repos_hides_its_loose_files(self):
        self.make()
        t = alley.Tree(self.d)
        self.assertTrue(t.collection)
        self.assertEqual(self.names(t, 0), ['repo'])

    def test_a_repo_shows_its_files_but_not_hidden_ones(self):
        self.make()
        t = alley.Tree(self.p('repo'))
        self.assertFalse(t.collection)
        self.assertEqual(self.names(t), ['src', 'README'])
        t.dots = True
        t.refresh()
        self.assertIn('.hidden', self.names(t))
        self.assertNotIn('node_modules', self.names(t))

    def test_reveal_opens_down_to_a_file(self):
        self.make()
        t = alley.Tree(self.p('repo'))
        t.reveal(self.p('repo', 'src', 'main.c'))
        self.assertEqual(t.current(), self.p('repo', 'src', 'main.c'))

    def test_terminal_goes_to_the_repo_top_within_the_workspace(self):
        self.make()
        t = alley.Tree(self.d)
        t.reveal(self.p('repo', 'src', 'main.c'))
        self.assertEqual(t.where(), self.p('repo'))

    def test_a_repo_row_is_its_name_alone(self):
        self.make()
        write(self.p('repo', '.git', 'HEAD'), 'ref: refs/heads/main\n')
        t = alley.Tree(self.d)
        t.icons = False
        frame = t.frame(40, 5)
        self.assertIn(alley.REPO_CLEAN + alley.SELECTED + '▸ repo'.ljust(39) + alley.RESET, frame)
        self.assertNotIn('main', frame)

    def test_icons_follow_name_then_extension(self):
        self.make()
        for n in ('package.json', 'x.json', 'MAIN.PY', 'Makefile', 'odd.zzz'):
            write(self.p('repo', n))
        glyph = lambda *parts: alley.icon(self.p(*parts), False)[0]
        self.assertEqual(glyph('repo', 'package.json'), '\ue71e ')
        self.assertEqual(glyph('repo', 'x.json'), '\ue60b ')
        self.assertEqual(glyph('repo', 'MAIN.PY'), '\ue606 ')
        self.assertEqual(glyph('repo', 'Makefile'), '\uf489 ')
        self.assertEqual(glyph('repo', 'odd.zzz'), alley.FILE_ICON[0] + ' ')
        self.assertEqual(alley.icon(self.p('repo'), False), ('\uf07b ', alley.rgb(alley.THEME['folder'])))   # a repo: a folder
        self.assertEqual(alley.icon(self.p('repo', 'src'), True), ('\uf07c ', alley.rgb(alley.THEME['folder'])))

    def test_icon_drawn_in_its_colour_the_name_in_the_rows(self):
        self.make()
        t = alley.Tree(self.p('repo'))
        t.icons = True
        t.sel = 0                           # src selected: README is drawn plain
        frame = t.frame(40, 5)
        sel = alley.SELECTED              # a bar under the row, the folder icon in its colour
        self.assertIn(sel + '▸ ' + alley.RESET + alley.rgb(alley.THEME['folder']) + sel + '\uf07b '
                      + alley.RESET + sel + 'src', frame)
        self.assertIn('  ' + alley.RESET + alley.rgb('#519aba') + '\ue609 ' + alley.RESET + 'README', frame)

    def test_workspace_starts_collapsed(self):
        write(self.p('a', 'inner.txt'))
        f = write(self.p('w.json'), '{"folders": [{"path": "a"}]}')
        self.assertEqual(self.names(alley.Tree(f)), ['a'])

    def test_workspace_folder_missing_is_faint(self):
        os.makedirs(self.p('a'))
        f = write(self.p('w.json'), '{"folders": [{"path": "a"}, {"path": "gone"}]}')
        t = alley.Tree(f)
        self.assertEqual([(os.path.basename(p), p in t.dim) for p, _ in t.rows],
                         [('a', False), ('gone', True)])


@unittest.skipUnless(alley.git(), 'needs git')
class GitState(Folder):
    """A repo with one change of each kind: a.txt changed, new.txt added,
    keep/b.txt deleted, u/ untracked."""
    def setUp(self):
        super().setUp()
        self.repo = self.p('repo')
        write(self.p('repo', 'a.txt'), 'a')
        write(self.p('repo', 'keep', 'b.txt'), 'b')
        write(self.p('repo', 'keep', 'c.txt'), 'c')
        self.git('init', '-q')
        self.git('add', '.')
        self.git('-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false',
                 'commit', '-qm', 'x')
        write(self.p('repo', 'a.txt'), 'changed')
        write(self.p('repo', 'new.txt'))
        self.git('add', 'new.txt')
        os.remove(self.p('repo', 'keep', 'b.txt'))
        write(self.p('repo', 'u', 'x', 'y.txt'))

    def git(self, *args):
        subprocess.run([alley.git(), '-C', self.repo, *args], check=True, capture_output=True)

    def tree(self, target):
        t = alley.Tree(target)
        t.icons = False
        t.git, t.dirty = alley.git_status(target)
        return t

    def test_status_letters_and_the_folders_holding_changes(self):
        codes, dirty = alley.git_status(self.repo)
        self.assertEqual(codes, {self.p('repo', 'a.txt'): 'M', self.p('repo', 'new.txt'): 'A',
                                 self.p('repo', 'keep', 'b.txt'): 'D', self.p('repo', 'u'): '?'})
        self.assertEqual(dirty, {self.repo, self.p('repo', 'keep')})

    def test_status_of_a_folder_goes_no_higher(self):
        codes, dirty = alley.git_status(self.p('repo', 'keep'))
        self.assertEqual((codes, dirty), ({self.p('repo', 'keep', 'b.txt'): 'D'}, {self.p('repo', 'keep')}))

    def test_outside_a_repo_nothing(self):
        os.makedirs(self.p('plain'))
        if alley.repo_top(self.d) == self.d:     # no repo above the temp folder
            self.assertEqual(alley.git_status(self.p('plain')), ({}, set()))

    def test_changed_file_in_its_colour_with_its_letter(self):
        frame = self.tree(self.repo).frame(40, 10)
        m = alley.GIT['M']
        self.assertIn(m + '  a.txt'.ljust(37) + ' M' + alley.RESET, frame)
        self.assertIn(m + alley.SELECTED + '▸ keep'.ljust(37) + ' ●' + alley.RESET, frame)  # selected; holds a change
        self.assertIn(alley.GIT['A'] + '  new.txt'.ljust(37) + ' A' + alley.RESET, frame)

    def test_inside_an_untracked_folder_everything_is_untracked(self):
        t = self.tree(self.repo)
        self.assertEqual(t.code(self.p('repo', 'u', 'x', 'y.txt')), '?')
        self.assertEqual(t.code(self.p('repo', 'keep', 'c.txt')), '')

    def test_repo_in_a_folder_of_repos_coloured_by_its_state(self):
        t = alley.Tree(self.d)
        t.icons = False
        self.assertEqual(t.watched(), [self.d, self.repo])
        t.git, t.dirty = alley.git_status(self.repo)
        frame = t.frame(40, 5)
        sel = alley.SELECTED
        self.assertIn(alley.REPO_DIRTY + sel + '▸ repo'.ljust(37) + alley.RESET + alley.GIT['M'] + sel + ' ●'
                      + alley.RESET, frame)
        t.git, t.dirty = {}, set()
        self.assertIn(alley.REPO_CLEAN + sel + '▸ repo'.ljust(39) + alley.RESET, t.frame(40, 5))

    def test_git_looked_at_in_the_background(self):
        b = alley.Background(alley.look_at_git, ({}, set()))
        b.ask(1.0, [self.repo])
        b.busy.join(10)
        self.assertEqual(b.result, alley.git_status(self.repo))
        self.assertEqual(b.asked, 1.0)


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
            'tree': {'open': [self.p('repo', 'src'), self.p('gone')], 'sel': f, 'dots': True},
            'ai': [{'cwd': self.p('repo'), 'sid': self.SID}, {'cwd': self.p('gone'), 'sid': 'junk'}],
            'terms': [self.p('repo', 'src'), self.p('gone')],
            'files': [f, self.p('gone.txt')]})
        self.assertEqual(alley.load_session(self.p('repo')), {
            'tree': {'open': [self.p('repo', 'src')], 'sel': f, 'dots': True},
            'ai': [{'cwd': self.p('repo'), 'sid': self.SID}, {'cwd': None, 'sid': None}],
            'terms': [self.p('repo', 'src'), None],
            'files': [f]})

    def test_nothing_saved_is_an_empty_session(self):
        empty = {'tree': {'open': [], 'sel': None, 'dots': False}, 'ai': [], 'terms': [], 'files': []}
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

    def test_tree_comes_back_as_it_was(self):
        write(self.p('repo', 'src', 'main.c'))
        t = alley.Tree(self.p('repo'))
        t.reveal(self.p('repo', 'src', 'main.c'))
        alley.save_session(self.p('repo'), {'tree': t.state(), 'ai': [], 'terms': [], 'files': []})
        again = alley.Tree(self.p('repo'))
        again.restore(alley.load_session(self.p('repo'))['tree'])
        self.assertEqual((again.open, again.current()), (t.open, self.p('repo', 'src', 'main.c')))

    def test_claude_keeps_one_conversation_for_each_pane(self):
        self.assertEqual(alley.ai_command('claude', self.SID), f'claude --session-id {self.SID}')
        write(self.p('claude', 'projects', '-somewhere', self.SID + '.jsonl'))
        self.assertEqual(alley.ai_command('claude', self.SID), f'claude --resume {self.SID}')
        self.assertEqual(alley.ai_command('/opt/bin/claude --model x', self.SID),
                         f'/opt/bin/claude --model x --resume {self.SID}')

    def test_any_other_ai_and_a_bad_id_run_as_they_are(self):
        self.assertEqual(alley.ai_command('sh', self.SID), 'sh')
        self.assertEqual(alley.ai_command('claude', 'x; rm -rf ~'), 'claude')


class Reveal(unittest.TestCase):
    def test_the_tree_hears_which_file_to_select(self):
        self.assertEqual(alley.keys_in('j' + alley.REVEAL.format('/a b/c.py') + 'k'),
                         ['j', ('reveal', '/a b/c.py'), 'k'])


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
        self.env, self.editor = dict(os.environ), alley.editor

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)
        alley.editor = self.editor

    def using(self, cmd, own=False):
        alley.editor = lambda: (cmd, own)

    def headless(self, path, more=(), args=()):
        """Alley's nvim on path, headless, with args before the files."""
        self.using([alley.alleys_nvim(), '--headless'])
        cmd = alley.editor_command([path, *more])
        i = cmd.index('--listen')
        del cmd[i:i + 2]
        files = 1 + len(more)
        return cmd[:-files] + list(args) + cmd[-files:]

    def test_alleys_nvim_is_its_own(self):
        self.using(['nvim'])
        self.assertEqual(alley.editor_command(['/a.py', '/b.py'], 12),
                         ['env', 'NVIM_APPNAME=alley-nvim', 'nvim', '--listen', alley.nvim_sock(),
                          '-u', alley.EDITOR_INIT, '+12', '/a.py', '/b.py'])

    def test_vim_numbers_the_lines_and_takes_alleys_colours(self):
        self.using(['vim'])
        cmd = alley.editor_command(['/a.py'])
        self.assertEqual(cmd[:3] + cmd[-1:], ['vim', '--cmd', 'set number', '/a.py'])
        self.assertIn(alley.EDITOR_COLOURS, cmd[4])

    def test_alley_editor_run_as_it_is(self):
        os.environ['ALLEY_EDITOR'] = '/opt/bin/nvim -u NONE'
        self.assertEqual(alley.editor_command(['/a.py']),
                         ['/opt/bin/nvim', '-u', 'NONE', '--listen', alley.nvim_sock(), '/a.py'])
        os.environ['ALLEY_EDITOR'] = 'vim'
        self.assertEqual(alley.editor_command(['/a.py']), ['vim', '/a.py'])

    def test_the_picker_opens_with_the_editor(self):
        self.using(['nvim'])
        os.environ['ALLEY_TARGET'] = alley.HERE
        cmd = alley.editor_command([], pick='search')
        self.assertEqual(cmd[-2:], ['-c', f'lua alley_pick("search", [==[{alley.HERE}]==])'])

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
io.stdout:write(' ' .. tostring(vim.fn.maparg('<C-LeftMouse>', 'n') ~= ''))
""")
            r = subprocess.run(self.headless(b, args=['-c', 'luafile ' + probe, '-c', 'qa!']),
                               capture_output=True, text=True, timeout=90, cwd=d)
            self.assertEqual(r.stdout.strip(), 'a.py:1 true')       # there, and ctrl+click goes

    @unittest.skipUnless(NVIM, 'needs nvim')
    def test_nvim_shows_the_open_files_as_tabs(self):
        with tempfile.TemporaryDirectory() as d:
            files = [write(os.path.join(d, *p), 'x\n') for p in (('main.py',), ('x', '__init__.py'), ('y', '__init__.py'))]
            probe = write(os.path.join(d, 'probe.lua'), """
local function bar() return vim.api.nvim_eval_statusline(vim.o.tabline, { use_tabline = true }).str end
local out = { bar() }
vim.api.nvim_buf_set_lines(0, 0, 0, false, { 'changed' })
out[#out + 1] = bar()
local bufs = vim.tbl_filter(function(b) return vim.bo[b].buflisted end, vim.api.nvim_list_bufs())
_G.alley_tab_go(bufs[2])
out[#out + 1] = vim.fn.expand('%:h:t') .. '/' .. vim.fn.expand('%:t')
_G.alley_tab_close(bufs[3])
out[#out + 1] = bar()
io.stdout:write(table.concat(out, '|'))
""")
            r = subprocess.run(self.headless(files[0], files[1:], ['-c', 'luafile ' + probe, '-c', 'qa!']),
                               capture_output=True, text=True, timeout=60)
            self.assertEqual(r.stdout.split('|'), [
                ' main.py ×  x/__init__.py ×  y/__init__.py × ',     # same names: their folders
                ' main.py ● ×  x/__init__.py ×  y/__init__.py × ',   # ● changes not saved
                'x/__init__.py',                                     # a click on a tab
                ' main.py ● ×  __init__.py × '])                     # its × closes it

    def test_install_and_nvim_look_for_the_server_in_one_place(self):
        for f in ('install.sh', 'Makefile', 'editor/alley.lua'):
            with open(os.path.join(alley.HERE, f)) as fh:
                self.assertIn('alley/venv', fh.read(), f)

    def test_vi_as_it_is(self):
        self.using(['vi'])
        self.assertEqual(alley.editor_command(['/a.py']), ['vi', '/a.py'])


class WindowResized(unittest.TestCase):
    def state(self, tree_cols, tree_lines, cell=(9, 22)):
        return {'wins': {1: {'id': 1, 'user_vars': {'role': 'tree'}, 'columns': tree_cols, 'lines': tree_lines}},
                'cell': cell}

    def test_a_pane_opening_is_no_resize_of_the_window(self):
        was = alley.window_size(self.state(34, 45))
        self.assertFalse(alley.resized(self.state(34, 45), was))      # the tree as it was
        self.assertFalse(alley.resized(self.state(35, 45), was))      # a column's rounding
        self.assertTrue(alley.resized(self.state(13, 45), was))       # narrower: kitty scaled it
        self.assertTrue(alley.resized(self.state(34, 30), was))       # lower
        self.assertTrue(alley.resized(self.state(34, 45, (10, 24)), was))   # the font's size


class Keys(unittest.TestCase):
    def test_terminal_input(self):
        data = 'j\x1b[A\x1b[6~\x1bOH\r\x1b[<0;5;7M\x1b[<0;5;7m\x1b[<65;1;1M\x1b'
        self.assertEqual(alley.keys_in(data), ['j', 'up', 'pgdn', 'home', 'enter',
                                               ('mouse', 0, 7), ('mouse', 65, 1), '\x1b'])


class ViEscape(unittest.TestCase):
    def test_what_vi_would_expand(self):
        self.assertEqual(alley.vi_escape('/a b/%#|x'), r'/a\ b/\%\#\|x')
        self.assertEqual(alley.vi_escape('/plain/f.c'), '/plain/f.c')


@unittest.skipUnless(shutil.which('bash') and shutil.which('git'), 'needs bash and git')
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
    def base(self, ai=1, viewer=False):
        """tree | (AI row over terminal), at the sizes kitty gives at first."""
        wins = [win(1, 'tree', 106, 53), win(3, 'term', 106, 26), win(2, 'ai', 106, 26)]
        ids = [2] + [10 + i for i in range(ai - 1)]
        wins += [win(i, 'ai', 50, 26) for i in ids[1:]]
        row = chain(ids)
        left = 1
        if viewer:
            left = split(True, 0.5, 1, 9)
            wins.append(win(9, 'viewer', 50, 53))
        return state(split(True, 0.5, left, split(False, 0.5, row, 3)), wins)

    def check(self, st):
        ext = alley.extent(st)
        apply(st, alley.plan(st), ext)
        W = ext[0] / CELL[0]
        root = st['pairs']
        return root, W

    def test_tree_width_and_terminal_height(self):
        root, W = self.check(self.base())
        self.assertAlmostEqual(root['bias'] * W, alley.TREE_COLS, delta=1.5)
        self.assertAlmostEqual(root['two']['bias'], 1 - alley.FOLLOW_SHARE, delta=0.03)

    def test_ai_panes_share_equally(self):
        st = self.base(ai=3)
        ext = alley.extent(st)
        apply(st, alley.plan(st), ext)
        row = st['pairs']['two']['one']                 # a | (b | c)
        self.assertAlmostEqual(row['bias'], 1 / 3, delta=0.02)
        self.assertAlmostEqual(row['two']['bias'], 1 / 2, delta=0.02)

    def test_viewer_takes_its_share(self):
        root, W = self.check(self.base(viewer=True))
        left = alley.TREE_COLS + alley.VIEWER_SHARE * (W - alley.TREE_COLS)
        self.assertAlmostEqual(root['bias'] * W, left, delta=1.5)
        self.assertAlmostEqual(root['one']['bias'] * left, alley.TREE_COLS, delta=1.5)

    def test_planned_twice_moves_nothing(self):
        st = self.base(ai=2, viewer=True)
        ext = alley.extent(st)
        apply(st, alley.plan(st), ext)
        self.assertEqual(alley.plan(st, ext), [])

    def test_foresee_split_and_close(self):
        st = self.base()
        after = alley.foresee_split(st, 1, 'viewer')
        self.assertEqual(after['pairs']['one']['two'], -1)
        back = alley.foresee_close(alley.foresee_split(st, 2, 'ai'), -1)
        self.assertEqual(back['pairs']['two']['one'], 2)

    def test_close_plans_only_through_splits_that_survive(self):
        st = self.base(viewer=True)
        after = alley.foresee_close(st, 9)
        for _, p in alley.plan(after, alley.extent(st), also=st):
            w, h = int(p['match'][3:]), p['axis'] == 'horizontal'
            self.assertEqual(alley._moved_by(st['pairs'], w, h), alley._moved_by(after['pairs'], w, h))


if __name__ == '__main__':
    unittest.main()
