"""Alley in a real kitty: one throwaway window, shells in the AI panes, driven
through its nvim's socket: the keys and the mouse as nvim takes them
(nvim_input, nvim_input_mouse), and what shows read back from nvim.
Skipped without kitty or a display."""
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)
import alley  # noqa: E402

KITTY = shutil.which('kitty') or next((os.path.expanduser(k) for k in alley.KITTY_PLACES
                                       if os.access(os.path.expanduser(k), os.X_OK)), None)
KITTY = KITTY if KITTY and (alley.kitty_version(KITTY) or (0, 0)) >= alley.KITTY_MIN else None
NVIM = alley.alleys_nvim()
NVIM = NVIM if NVIM and (alley.nvim_version(NVIM) or (0, 0)) >= alley.NVIM_MIN else None
DISPLAY = sys.platform == 'darwin' or os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')
# Alley's nvim plugins (make install): the tree, the finder, the search
DATA = os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share')
PLUGINS = all(os.path.isdir(os.path.join(DATA, 'alley-nvim', 'site', 'pack', 'alley', 'start', p))
              for p in ('mini.nvim', 'nvim-tree.lua'))
# and Python's language server
SERVER = PLUGINS and (shutil.which('jedi-language-server')
                      or os.path.exists(os.path.join(DATA, 'alley', 'venv', 'bin', 'jedi-language-server')))
READY = KITTY and NVIM and PLUGINS and DISPLAY


def png(path, w, h, rgb):
    raw = b''.join(b'\0' + bytes(rgb) * w for _ in range(h))

    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    with open(path, 'wb') as fh:
        fh.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
                 + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))


class Alley:
    """A throwaway Alley on target, and ways to drive it."""
    def start(self, target, env=None):
        self.kitty = subprocess.Popen([os.path.join(REPO, 'alley'), target],
                                      env=dict(os.environ, ALLEY_AI='sh', ALLEY_DEBUG='1', **(env or {})),
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # ALLEY_DEBUG: its pid is kitty's
        os.environ['ALLEY_NVIM'] = os.path.join(tempfile.gettempdir(), f'alley-{self.kitty.pid}.nvim')
        end = time.time() + 20
        while time.time() < end and Alley.lua('#vim.tbl_filter(function(w) return vim.w[w].alley == "ai" end,'
                                              ' vim.api.nvim_tabpage_list_wins(0))') in ('', '0'):
            time.sleep(0.2)                 # until its panes are laid down
        time.sleep(1.5)

    def stop(self):
        self.kitty.terminate()
        self.kitty.wait(10)

    @staticmethod
    def say(expr):
        return (alley.nvim_remote('--remote-expr', expr) or '').strip()

    @staticmethod
    def lua(value):
        """value, a Lua expression, as nvim prints it."""
        return Alley.say(f"execute({alley.vim_string('lua print(' + value + ')')})")

    def windows(self):
        """Each of nvim's windows, left to right then top to bottom: (kind,
        width, height, row, col, window id)."""
        out = self.lua("vim.json.encode(vim.tbl_map(function(w) local p = vim.api.nvim_win_get_position(w) "
                       "local b = vim.api.nvim_win_get_buf(w) return { vim.bo[b].filetype == 'NvimTree' and 'tree' "
                       "or vim.w[w].alley or 'files', vim.api.nvim_win_get_width(w), vim.api.nvim_win_get_height(w), "
                       "p[1], p[2], w } end, vim.tbl_filter(function(w) return vim.api.nvim_win_get_config(w).relative "
                       "== '' end, vim.api.nvim_tabpage_list_wins(0))))")
        return sorted((tuple(w) for w in json.loads(out or '[]')), key=lambda w: (w[4], w[3]))

    def of(self, kind):
        return [w for w in self.windows() if w[0] == kind]

    KEYS = {'close': '<C-w>', 'new': '<C-S-CR>', 'find': '<C-A-p>', 'search': '<C-A-f>'}

    def key(self, action):
        """One of Alley's keys, pressed (editor/panes.lua)."""
        self.say(f"nvim_input({alley.vim_string(self.KEYS[action])})")
        time.sleep(0.6)

    def pick(self, what):
        self.key(what)
        time.sleep(0.3)

    def type(self, keys):
        alley.nvim_remote('--remote-send', keys)
        time.sleep(0.5)

    def mouse(self, row, col, action='press', mods='', button='left'):
        """The mouse at the screen's row and col (from 0), as nvim takes it."""
        self.say(f"nvim_input_mouse({alley.vim_string(button)}, {alley.vim_string(action)}, "
                 f"{alley.vim_string(mods)}, 0, {row}, {col})")

    def click(self, row, col):
        self.mouse(row, col)
        self.mouse(row, col, 'release')
        time.sleep(0.8)

    def tree_line(self, name):
        """The tree's line holding name (from 0), its text, and where name starts in it."""
        tree = self.of('tree')[0]
        lines = self.lua("table.concat(vim.api.nvim_buf_get_lines(vim.api.nvim_win_get_buf({}), 0, -1, false), "
                         "'\\n')".format(tree[5])).split('\n')
        i = next(i for i, line in enumerate(lines) if line.rstrip().endswith(name))
        return i, lines[i], lines[i].index(name)

    def tree_row(self, name):
        """The screen row and col of name in the tree."""
        tree = self.of('tree')[0]
        i, _, at = self.tree_line(name)
        return tree[3] + i, tree[4] + at

    def in_front(self):
        return self.say("expand('%:t')")

    def term_prompt(self):
        """The last prompt in the terminal under the tree."""
        term = self.of('term')[0]
        lines = self.lua("table.concat(vim.api.nvim_buf_get_lines(vim.api.nvim_win_get_buf({}), 0, -1, false), "
                         "'\\n')".format(term[5])).split('\n')
        return [line.strip() for line in lines if line.strip().endswith('$')][-1]


@unittest.skipUnless(READY, 'needs kitty 0.42, Alley\'s nvim and its plugins (make install), a display')
class InKitty(unittest.TestCase, Alley):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = cls.d = os.path.realpath(cls.tmp.name)
        os.makedirs(os.path.join(d, 'repo', '.git'))
        os.makedirs(os.path.join(d, 'repo', 'src'))
        os.makedirs(os.path.join(d, 'repo', 'lib', '.git'))     # a repository inside it
        if shutil.which('git'):             # and two real ones: one with a change, one clean
            for name in ('changed', 'clean'):
                subprocess.run(['git', 'init', '-q', os.path.join(d, 'repo', name)], check=True)
            with open(os.path.join(d, 'repo', 'changed', 'new.txt'), 'w') as fh:
                fh.write('not yet added\n')
        with open(os.path.join(d, 'repo', 'src', 'notes.txt'), 'w') as fh:
            fh.write('plain text notes\n')
        with open(os.path.join(d, 'repo', 'a.py'), 'w') as fh:
            fh.write('def plan():\n    return 1\n')
        with open(os.path.join(d, 'repo', 'b.py'), 'w') as fh:
            fh.write('from a import plan\n\nplan()\n')
        png(os.path.join(d, 'repo', 'red.png'), 64, 48, (180, 40, 40))
        cls.env = dict(os.environ)
        os.environ['XDG_STATE_HOME'] = os.path.join(d, 'state')
        Alley.start(cls, os.path.join(d, 'repo'))

    @classmethod
    def tearDownClass(cls):
        Alley.stop(cls)
        os.environ.clear()
        os.environ.update(cls.env)
        cls.tmp.cleanup()

    # tests, in name order
    def test_1_the_tree_over_its_terminal_an_ai_pane_no_file_window(self):
        wins = self.windows()
        self.assertEqual([w[0] for w in wins], ['tree', 'term', 'ai'])
        tree, term, ai = wins
        self.assertEqual(tree[1], int(os.environ.get('ALLEY_TREE_WIDTH') or 40))
        self.assertEqual((term[4], term[3] > tree[3]), (tree[4], True))   # under the tree
        self.assertEqual(self.term_prompt(), 'repo $')                    # where the panes start

    @unittest.skipUnless(shutil.which('git'), 'needs git')
    def test_1b_the_tree_colours_a_repository_by_its_changes(self):
        time.sleep(1)                       # git asked in the background

        def groups(name):                   # the highlights on name, at its first byte
            i, line, at = self.tree_line(name)
            tree = self.of('tree')[0]
            return self.lua("vim.json.encode(vim.tbl_map(function(e) return e.opts.hl_group end, "
                            f"vim.inspect_pos(vim.api.nvim_win_get_buf({tree[5]}), {i}, "
                            f"{len(line[:at].encode())}).extmarks))")
        self.assertIn('NvimTreeGitFolderDirtyHL', groups('changed'))        # teal: a change
        self.assertNotIn('NvimTreeGitFolderDirtyHL', groups('clean'))
        self.assertEqual(self.lua("vim.api.nvim_get_hl(0, { name = 'NvimTreeFolderIcon' }).fg"), str(0xdcb67a))

    def test_2_a_file_opens_in_its_window_beside_the_tree(self):
        alley.open_file(os.path.join(self.d, 'repo', 'src', 'notes.txt'))
        time.sleep(0.5)
        self.assertEqual(self.in_front(), 'notes.txt')
        tree, term, files, ai = self.windows()
        self.assertEqual([w[0] for w in (tree, term, files, ai)], ['tree', 'term', 'files', 'ai'])
        self.assertEqual((term[4], term[3] > tree[3]), (tree[4], True))   # the terminal still under the tree
        self.assertEqual(files[2], ai[2])                                 # both full height
        self.assertLessEqual(abs(files[1] - ai[1]), 1)                    # and alike in width
        self.assertEqual(self.term_prompt(), 'repo $')                    # its shell carried on

    def test_3_a_click_in_the_tree_opens_a_file(self):
        self.click(*self.tree_row('a.py'))
        self.assertEqual(self.in_front(), 'a.py')

    def test_4_an_image_opens_as_a_file_does_drawn_by_kitty(self):
        alley.open_file(os.path.join(self.d, 'repo', 'red.png'))
        time.sleep(1)
        self.assertEqual(self.in_front(), 'red.png')
        cells = self.lua("table.concat(vim.api.nvim_buf_get_lines(0, 0, -1, false), '')")
        self.assertIn(chr(0x10EEEE), cells)                       # kitty's image cells
        self.assertIn('red.png', self.lua('alley_tabs()'))         # a tab, as a file has

    def test_5_closing_the_last_file_closes_its_window(self):
        for _ in range(3):                  # notes.txt, a.py, red.png
            self.type(f"<C-\\><C-N><Cmd>{self.lua('vim.api.nvim_win_get_number(' + str(self.of('files')[0][5]) + ')')}wincmd w<CR>")
            self.key('close')
        self.assertEqual([w[0] for w in self.windows()], ['tree', 'term', 'ai'])
        self.assertEqual(self.lua('alley_tabs()'), '%#TabLineFill#')

    def test_6_close_leaves_the_tree_its_terminal_and_the_last_ai_pane(self):
        for n in (1, 2, 3):
            self.type(f'<C-\\><C-N><Cmd>{n}wincmd w<CR>')
            self.key('close')
        self.assertEqual([w[0] for w in self.windows()], ['tree', 'term', 'ai'])

    def test_7_ai_panes_side_by_side_to_three_then_in_rows(self):
        for _ in range(3):
            self.key('new')
        ai = self.of('ai')
        self.assertEqual(len({w[4] for w in ai}), 3)                         # three columns
        first = [w for w in ai if w[4] == ai[0][4]]
        self.assertEqual(len(first), 2)                                      # the 4th under the 1st
        self.assertLessEqual(abs(first[0][2] - first[1][2]), 1)              # sharing its height
        self.assertTrue(all(abs(w[1] - ai[0][1]) <= 1 for w in ai))          # all alike in width
        self.type(f'<C-\\><C-N><Cmd>{len(self.windows())}wincmd w<CR>')
        for _ in range(4):
            self.key('close')
        self.assertEqual(len(self.of('ai')), 1)

    def test_8_the_terminal_follows_the_tree_to_the_repository(self):
        self.type('<C-\\><C-N><Cmd>1wincmd w<CR>')
        self.click(*self.tree_row('lib'))   # a repository of its own
        self.assertEqual(self.term_prompt(), 'lib $')
        self.type('<C-\\><C-N><Cmd>1wincmd w<CR>')
        self.click(*self.tree_row('a.py'))  # the outer one's
        self.assertEqual(self.term_prompt(), 'repo $')

    def test_9_finder_opens_a_file(self):
        self.pick('find')
        self.type('notes')
        self.type('<CR>')
        self.assertEqual(self.in_front(), 'notes.txt')

    def test_9b_search_opens_the_file_at_the_line(self):
        self.pick('search')
        self.type('return 1')
        time.sleep(0.5)
        self.type('<CR>')
        self.assertEqual(self.say("expand('%:t') . ':' . line('.')"), 'a.py:2')

    @unittest.skipUnless(SERVER, 'needs jedi-language-server (make install)')
    def test_9e_ctrl_hover_underlines_what_has_a_definition(self):
        alley.open_file(os.path.join(self.d, 'repo', 'b.py'))
        time.sleep(4)                       # the language server up
        files = self.of('files')[0]
        row, col = files[3] + 2, files[4] + 4 + 1          # 'plan' on line 3, past the numbers
        underlined = lambda: self.lua('#vim.api.nvim_buf_get_extmarks(0, vim.api.nvim_create_namespace("alley-hover"), 0, -1, {})')
        self.mouse(row, col, 'move', 'C', 'move')
        time.sleep(1.5)
        self.assertEqual(underlined(), '1')
        self.mouse(row, col + 1, 'move', '', 'move')
        time.sleep(0.5)
        self.assertEqual(underlined(), '0')

    @unittest.skipUnless(SERVER, 'needs jedi-language-server (make install)')
    def test_9f_a_jump_goes_to_another_file_in_a_new_tab(self):
        alley.open_file(os.path.join(self.d, 'repo', 'b.py'))
        time.sleep(4)
        self.lua('vim.api.nvim_win_set_cursor(0, {3, 0}) or vim.lsp.buf.definition()')
        time.sleep(2)
        self.assertEqual(self.say("expand('%:t') . ':' . line('.')"), 'a.py:1')
        tabs = self.lua('alley_tabs()')
        self.assertIn('b.py', tabs)
        self.assertIn('a.py', tabs)

    def test_9g_close_key_in_the_file_window_closes_the_file_in_front(self):
        alley.open_file(os.path.join(self.d, 'repo', 'a.py'))
        alley.open_file(os.path.join(self.d, 'repo', 'b.py'))
        time.sleep(0.5)
        self.key('close')                   # two or more open: the one in front goes
        tabs = self.lua('alley_tabs()')
        self.assertNotIn('b.py', tabs)
        self.assertIn('a.py', tabs)

    def test_9z_another_window_size_lays_the_panes_out_again(self):
        tree = self.of('tree')[0]
        self.lua(f'vim.api.nvim_win_set_width({tree[5]}, 10)')
        self.say("execute('doautocmd VimResized')")
        self.assertEqual(self.of('tree')[0][1], tree[1])


@unittest.skipUnless(READY, 'needs kitty 0.42, Alley\'s nvim and its plugins (make install), a display')
class Reopened(unittest.TestCase, Alley):
    """Alley opened on a saved session: its AI panes, their folders and
    conversations, and the files as they were; and saved again as it runs."""
    SIDS = [str(uuid.uuid4()), str(uuid.uuid4())]

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = os.path.realpath(cls.tmp.name)
        cls.repo, cls.src = os.path.join(d, 'repo'), os.path.join(d, 'repo', 'src')
        os.makedirs(os.path.join(cls.repo, '.git'))
        os.makedirs(cls.src)
        cls.notes = os.path.join(cls.src, 'notes.txt')
        with open(cls.notes, 'w') as fh:
            fh.write('plain text notes\n')
        cls.env = dict(os.environ)
        os.environ['XDG_STATE_HOME'] = os.path.join(d, 'state')
        cls.saved = {'ai': [{'cwd': cls.repo, 'sid': cls.SIDS[0]}, {'cwd': cls.src, 'sid': cls.SIDS[1]}],
                     'files': [cls.notes]}
        os.makedirs(alley.state_dir())
        with open(alley.session_file(cls.repo), 'w') as fh:
            json.dump(dict(cls.saved, target=cls.repo), fh)
        Alley.start(cls, cls.repo)

    @classmethod
    def tearDownClass(cls):
        Alley.stop(cls)
        os.environ.clear()
        os.environ.update(cls.env)
        cls.tmp.cleanup()

    def test_1_ai_panes_folders_and_conversations_back(self):
        ai = [w[5] for w in self.of('ai')]
        self.assertEqual([self.lua(f'vim.w[{w}].alley_sid') for w in ai], self.SIDS)
        self.assertEqual([self.lua(f'vim.w[{w}].alley_cwd') for w in ai], [self.repo, self.src])

    def test_2_the_files_back(self):
        files = self.of('files')[0]
        self.assertEqual(self.lua(f'vim.api.nvim_buf_get_name(vim.api.nvim_win_get_buf({files[5]}))'), self.notes)

    def test_3_saved_again_as_it_runs(self):
        time.sleep(6)
        again = alley.load_session(self.repo)
        self.assertEqual((again['ai'], again['files']), (self.saved['ai'], self.saved['files']))


if __name__ == '__main__':
    unittest.main()
