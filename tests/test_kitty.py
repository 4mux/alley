"""Alley in a real kitty: one throwaway window, shells in the AI panes, driven
through its socket and by typing into the tree. Skipped without kitty or a display."""
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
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
DISPLAY = sys.platform == 'darwin' or os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')
# Alley's nvim with its plugins (make install): the tree, the finder, the search
DATA = os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share')
PLUGINS = alley.alleys_nvim() and all(os.path.isdir(os.path.join(
    DATA, 'alley-nvim', 'site', 'pack', 'alley', 'start', p)) for p in ('mini.nvim', 'nvim-tree.lua'))
# and Python's language server, with an nvim of 0.11.3 or later
SERVER = PLUGINS and os.path.exists(os.path.join(DATA, 'alley', 'nvim', 'bin', 'nvim')) and (
    shutil.which('jedi-language-server') or os.path.exists(os.path.join(DATA, 'alley', 'venv', 'bin', 'jedi-language-server')))


def png(path, w, h, rgb):
    raw = b''.join(b'\0' + bytes(rgb) * w for _ in range(h))

    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    with open(path, 'wb') as fh:
        fh.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
                 + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))


@unittest.skipUnless(KITTY and DISPLAY, 'needs kitty 0.42 or later and a display')
class InKitty(unittest.TestCase):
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
            os.makedirs(os.path.join(d, 'repo', 'changed', 'clips'))     # what git ignores
            with open(os.path.join(d, 'repo', 'changed', '.gitignore'), 'w') as fh:
                fh.write('clips/\n')
            with open(os.path.join(d, 'repo', 'changed', 'clips', 'one.mp4'), 'w') as fh:
                fh.write('x\n')
        with open(os.path.join(d, 'repo', 'src', 'notes.txt'), 'w') as fh:
            fh.write('plain text notes\n')
        with open(os.path.join(d, 'repo', 'a.py'), 'w') as fh:
            fh.write('def plan():\n    return 1\n')
        with open(os.path.join(d, 'repo', 'b.py'), 'w') as fh:
            fh.write('from a import plan\n\nplan()\n')
        png(os.path.join(d, 'repo', 'red.png'), 64, 48, (180, 40, 40))
        png(os.path.join(d, 'repo', 'blue.png'), 48, 64, (40, 60, 180))
        cls.kitty = subprocess.Popen([os.path.join(REPO, 'alley'), os.path.join(d, 'repo')],
                                     env=dict(os.environ, ALLEY_AI='sh', ALLEY_DEBUG='1'),  # stays: its pid is kitty's
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.environ['KITTY_LISTEN_ON'] = f'unix:/tmp/alley-{cls.kitty.pid}'
        end = time.time() + 15
        while time.time() < end and not (alley.tab_state() or {}).get('wins', {}).get(1, {}).get(
                'user_vars', {}).get('cell'):
            time.sleep(0.2)                 # until the editor pane is up and has measured
        time.sleep(3)                       # and its keeper has laid the panes out

    @classmethod
    def tearDownClass(cls):
        cls.kitty.terminate()
        cls.kitty.wait(10)
        cls.tmp.cleanup()

    # helpers
    def st(self):
        return alley.tab_state()

    def kinds(self):
        return sorted(alley.kind(w) for w in self.st()['wins'].values())

    def text(self, kind):
        w = alley.find(self.st(), kind)
        return alley.kc('get-text', match=f"id:{w[-1]['id']}").get('data', '') if w else ''

    def focused(self):
        return next(alley.kind(w) for w in self.st()['wins'].values() if w['is_active'])

    def focus(self, kind, i=0):
        alley.kc('focus-window', match=f"id:{alley.find(self.st(), kind)[i]['id']}")
        time.sleep(0.15)

    def press(self, action):
        """A close or new-window key, run as kitty.conf runs it."""
        alley.kc('launch', type='background', args=[os.path.join(REPO, 'alley'), '--key', action])
        time.sleep(1)

    def type_in_editor(self, key):
        """A key as kitty hands it to the editor's nvim (kitty.conf: in the
        editor, the close key and the finder's go straight to nvim)."""
        alley.kc('send-key', match='var:role=editor', keys=[key])
        time.sleep(1)

    def steps(self, act, settle=1.2):
        """How many layouts the window passes through while act happens."""
        def snap():
            s = self.st()
            return tuple(sorted((w['id'], w['columns'], w['lines']) for w in s['wins'].values())) if s else ()
        seen, stop = [snap()], []

        def spy():
            while not stop:
                s = snap()
                if s and s != seen[-1]:
                    seen.append(s)
        t = threading.Thread(target=spy)
        t.start()
        act()
        time.sleep(settle)
        stop.append(1)
        t.join()
        return len(seen) - 1

    def pick(self, what):
        """The finder or the search, opened as kitty.conf's keys open it."""
        alley.kc('launch', type='background', args=[os.path.join(REPO, 'alley'), '--pick', what])
        time.sleep(1)

    def editor_says(self, expr):
        return (alley.nvim_remote('--remote-expr', expr) or '').strip()

    def wide(self):
        return alley.find(self.st(), 'editor')[0]['columns'] > alley.TREE_COLS + 1

    def row_of(self, text):
        """The screen row (from 1) and column (from 1) of text in the editor pane."""
        rows = self.text('editor').split('\n')
        y = next(i for i, r in enumerate(rows) if text in r)
        return y + 1, rows[y].index(text) + 2

    # tests, in name order
    def test_1_starts_with_the_editor_narrow_a_terminal_under_it(self):
        self.assertEqual(self.kinds(), ['ai', 'editor', 'term'])
        self.assertFalse(self.wide())
        st = self.st()
        editor, term, ai = (alley.find(st, k)[0] for k in ('editor', 'term', 'ai'))
        self.assertAlmostEqual(editor['columns'], alley.TREE_COLS, delta=1)
        self.assertEqual(alley.leaves(st['pairs']['one']), [editor['id'], term['id']])  # the terminal under it
        self.assertGreaterEqual(ai['lines'], editor['lines'] + term['lines'])         # the AI pane full height
        self.assertEqual(self.prompt(), 'repo $')                   # Alley's prompt, where the panes start
        if PLUGINS:
            self.assertIn('a.py', self.text('editor'))
            self.assertIn('src', self.text('editor'))
            self.assertEqual(self.text('editor').split('\n')[0].strip(), '')   # no tab: no file open

    def colours(self, name):
        """The colours kitty draws name's row of the tree in: its icon's, its own."""
        rows = alley.kc('get-text', match='var:role=editor', ansi=True)['data'].split('\n')
        row = next(r for r in rows if re.search(r'm\s*' + re.escape(name) + r'(\x1b|\s|$)', r))
        found = re.findall(r'38[:;]2[:;]+(\d+)[:;](\d+)[:;](\d+)[^m]*m([^\x1b]*)', row)
        return ['#%02x%02x%02x' % (int(r), int(g), int(b)) for r, g, b, text in found if text.strip()]

    def tree_groups(self, name):
        """The highlights on name in the tree, at its first byte."""
        lines = self.editor_says('join(getbufline(winbufnr(1), 1, "$"), "\n")').split('\n')
        i = next(i for i, line in enumerate(lines) if line.rstrip().endswith(name))
        at = len(lines[i][:lines[i].index(name)].encode())
        return self.editor_says(f"luaeval('vim.json.encode(vim.tbl_map(function(e) return e.opts.hl_group end, "
                                f"vim.inspect_pos(vim.fn.winbufnr(1), {i}, {at}).extmarks))')")

    @unittest.skipUnless(PLUGINS and shutil.which('git'), "needs Alley's nvim, its plugins and git")
    def test_1c_a_folder_git_ignores_stays_when_a_file_is_made_in_it(self):
        try:
            self.select('changed')
            alley.nvim_remote('--remote-send', '<CR>')          # open it
            time.sleep(0.8)
            self.select('clips')
            alley.nvim_remote('--remote-send', 'akk<CR>')       # a file made in it, as the tree makes one
            time.sleep(1.5)
            self.assertEqual(self.editor_says('mode()'), 'n')  # nvim not stopped at "Press ENTER"
            self.assertIn('NvimTreeOpenedFolderName', self.tree_groups('clips'))      # still there
            self.assertTrue(os.path.exists(os.path.join(self.d, 'repo', 'changed', 'clips', 'kk')))
        finally:
            self.select('changed')
            alley.nvim_remote('--remote-send', '<CR>')          # closed again
            self.select('a.py')             # the terminal back to the repository's top

    @unittest.skipUnless(PLUGINS and shutil.which('git'), "needs Alley's nvim, its plugins and git")
    def test_1b_the_tree_colours_a_repository_by_its_changes(self):
        time.sleep(1)                       # git asked in the background
        self.assertEqual(self.colours('changed'), ['#dcb67a', '#3ddbd9'])   # yellow icon, teal: a change
        self.assertEqual(self.colours('clean'), ['#dcb67a', '#d0d0d0'])     # the text's colour

    def test_2_a_file_opens_beside_the_tree_in_one_move(self):
        notes = os.path.join(self.d, 'repo', 'src', 'notes.txt')
        self.assertEqual(self.steps(lambda: alley.open_file(notes)), 1)
        self.assertTrue(self.wide())
        self.assertIn('plain text notes', self.text('editor'))
        self.assertEqual(self.focused(), 'editor')

    @unittest.skipUnless(PLUGINS, "needs Alley's nvim and its plugins (make install)")
    def test_3_a_click_in_the_tree_opens_a_file_and_stays_in_the_tree(self):
        y, x = self.row_of('a.py')
        alley.kc('send-text', match='var:role=editor', data=f'text:\x1b[<0;{x};{y}M\x1b[<0;{x};{y}m')
        time.sleep(1.2)
        self.assertIn('def plan', self.text('editor'))
        self.assertEqual(self.editor_says('&filetype'), 'NvimTree')    # the cursor still in the tree
        alley.nvim_remote('--remote-send', '<CR>')                       # Enter: to the file
        time.sleep(0.5)
        self.assertEqual(self.editor_says("expand('%:t')"), 'a.py')

    @unittest.skipUnless(PLUGINS, "needs Alley's nvim (make install)")
    def test_4_an_image_opens_beside_the_tree_as_a_file_does(self):
        alley.open_file(os.path.join(self.d, 'repo', 'red.png'))
        time.sleep(1.2)
        self.assertEqual(self.kinds(), ['ai', 'editor', 'term'])
        self.assertTrue(self.wide())
        self.assertEqual(self.editor_says("expand('%:t')"), 'red.png')
        rows = self.text('editor').split('\n')
        self.assertIn('red.png', rows[0])                 # a tab, as a file has
        cells = [r.split('│', 1)[1] for r in rows if '│' in r]
        self.assertTrue(any(chr(0x10EEEE) in c for c in cells))   # kitty's image cells, beside the tree
        self.assertFalse(any(chr(0x10EEEE) in r.split('│', 1)[0] for r in rows if '│' in r))

    def test_5_closing_the_last_file_leaves_the_tree_narrow(self):
        self.focus('editor')
        for _ in range(4):                  # notes.txt, a.py, red.png: each tab, then nothing more
            self.type_in_editor('ctrl+w')
        self.assertFalse(self.wide())
        self.assertEqual(self.kinds(), ['ai', 'editor', 'term'])
        if PLUGINS:
            self.assertIn('a.py', self.text('editor'))      # the tree, alone

    def test_6_keys_keep_the_three_panes(self):
        self.focus('editor')
        self.press('new')
        self.assertEqual(self.kinds(), ['ai', 'editor', 'term'])
        self.focus('ai')
        self.press('close')
        self.focus('term')
        self.press('close')
        self.assertEqual(self.kinds(), ['ai', 'editor', 'term'])

    def test_7_new_and_close_ai_panes_share_the_row(self):
        self.focus('ai')
        self.assertEqual(self.steps(lambda: self.press('new'), settle=0.2), 1)
        self.press('new')
        cols = [w['columns'] for w in alley.find(self.st(), 'ai')]
        self.assertEqual(len(cols), 3)
        self.assertLessEqual(max(cols) - min(cols), 2)
        self.assertEqual(self.steps(lambda: self.press('new'), settle=0.2), 1)    # the 4th: under the 1st
        st = self.st()
        first, fourth = (st['wins'][w] for w in alley.ai_columns(st['pairs']['two'])[0])
        self.assertEqual(fourth['columns'], first['columns'])
        self.assertLessEqual(abs(fourth['lines'] - first['lines']), 1)
        self.focus('ai', 1)
        for _ in range(4):
            self.press('close')
        self.assertEqual(self.kinds(), ['ai', 'editor', 'term'])

    def prompt(self):
        rows = [r.strip() for r in self.text('term').split('\n')]
        return [r for r in rows if r.endswith('$')][-1]

    def select(self, name):
        """The tree's cursor on name, as moving it there does."""
        alley.nvim_remote('--remote-send', '<C-\\><C-N><Cmd>1wincmd w<CR>')
        lines = self.editor_says('join(getbufline(winbufnr(1), 1, "$"), "\n")').split('\n')
        row = next(i for i, line in enumerate(lines) if line.rstrip().endswith(name)) + 1
        alley.nvim_remote('--remote-send', f'<Cmd>call cursor({row}, 1)<CR>')
        time.sleep(0.8)

    @unittest.skipUnless(PLUGINS, "needs Alley's nvim and its plugins (make install)")
    def test_8_the_terminal_follows_the_tree_to_the_repository(self):
        self.assertEqual(self.prompt(), 'repo $')
        self.select('lib')                  # a repository of its own
        self.assertEqual(self.prompt(), 'lib $')
        self.select('a.py')                 # the outer one's
        self.assertEqual(self.prompt(), 'repo $')
        alley.kc('send-text', match='var:role=term', data='text:sleep 2\r')
        time.sleep(0.3)
        self.select('lib')                  # the shell busy: nothing typed into it
        time.sleep(2)
        self.assertEqual(self.prompt(), 'repo $')

    @unittest.skipUnless(PLUGINS, "needs Alley's nvim and its plugins (make install)")
    def test_9_finder_opens_a_file_beside_the_tree(self):
        self.focus('ai')
        self.pick('find')
        self.assertEqual(self.focused(), 'editor')
        alley.kc('send-text', match='var:role=editor', data='text:notes')
        time.sleep(0.7)
        alley.kc('send-text', match='var:role=editor', data='text:\r')
        time.sleep(1.5)
        self.assertEqual(self.editor_says("expand('%:t')"), 'notes.txt')
        self.assertTrue(self.wide())

    @unittest.skipUnless(PLUGINS, "needs Alley's nvim and its plugins (make install)")
    def test_9b_search_opens_the_file_at_the_line(self):
        self.focus('editor')
        alley.kc('send-text', match='var:role=editor', data='text:\x1b')   # insert mode or not
        self.type_in_editor('ctrl+alt+f')       # in the editor: nvim's own key
        alley.kc('send-text', match='var:role=editor', data='text:return 1')
        time.sleep(1)
        alley.kc('send-text', match='var:role=editor', data='text:\r')
        time.sleep(1.5)
        self.assertEqual(self.editor_says("expand('%:t') . ':' . line('.')"), 'a.py:2')

    @unittest.skipUnless(SERVER, 'needs nvim 0.11.3 and jedi-language-server (make install)')
    def test_9e_ctrl_hover_underlines_what_has_a_definition(self):
        alley.open_file(os.path.join(self.d, 'repo', 'b.py'))
        time.sleep(4)                       # the language server up
        rows = self.text('editor').split('\n')
        y = next(i for i, r in enumerate(rows) if r.rstrip().endswith('3 plan()'))
        x = rows[y].rindex('plan') + 2      # a cell inside the name, counted from 1
        underlined = lambda: self.editor_says(
            "luaeval('#vim.api.nvim_buf_get_extmarks(0, vim.api.nvim_create_namespace(\"alley-hover\"), 0, -1, {})')")
        move = lambda button, x: alley.kc('send-text', match='var:role=editor',
                                          data=f'text:\x1b[<{button};{x};{y + 1}M')
        move(51, x)                         # the mouse moving, ctrl held
        time.sleep(1.5)
        self.assertEqual(underlined(), '1')
        move(35, x + 1)                     # moving on a cell, ctrl let go (nvim
                                            # takes no move within one cell)
        time.sleep(0.5)
        self.assertEqual(underlined(), '0')

    @unittest.skipUnless(SERVER, 'needs nvim 0.11.3 and jedi-language-server (make install)')
    def test_9f_a_jump_goes_to_another_file_in_a_new_tab(self):
        alley.open_file(os.path.join(self.d, 'repo', 'b.py'))
        time.sleep(4)
        self.editor_says("luaeval('vim.api.nvim_win_set_cursor(0, {3, 0}) or vim.lsp.buf.definition()')")
        time.sleep(2)
        self.assertEqual(self.editor_says("expand('%:t') . ':' . line('.')"), 'a.py:1')
        tabs = self.text('editor').split('\n')[0]          # the editor's tabs, along its top
        self.assertIn('b.py', tabs)
        self.assertIn('a.py', tabs)

    def test_9g_close_key_in_the_editor_closes_the_file_in_front(self):
        alley.open_file(os.path.join(self.d, 'repo', 'a.py'))
        time.sleep(1)
        alley.open_file(os.path.join(self.d, 'repo', 'b.py'))
        time.sleep(1)
        self.focus('editor')
        self.type_in_editor('ctrl+shift+w')     # two or more open: the one in front goes
        tabs = self.text('editor').split('\n')[0]
        self.assertNotIn('b.py', tabs)
        self.assertIn('a.py', tabs)
        for _ in range(4):                  # down to none: the tree alone, narrow
            self.type_in_editor('ctrl+w')
        self.assertFalse(self.wide())

    def test_9y_a_layout_that_lands_off_is_left_there_not_chased(self):
        # the plan's figures off (a cell 1 pixel wide makes each resize
        # overshoot), as a window of no whole number of cells (macOS,
        # maximized) can make them: after a window's change, kitty scales the
        # panes and Alley lays them out once, whatever they land at
        st = self.st()
        editor = alley.find(st, 'editor')[0]
        cell, wide = editor['user_vars']['cell'], sum(w['columns'] for w in st['wins'].values())
        alley.kc('set-user-vars', match=f"id:{editor['id']}", var=[f"cell=1x{cell.split('x')[1]}"])
        try:
            alley.kc('resize-os-window', match=f"id:{editor['id']}", action='resize', unit='cells',
                     width=wide - 40, height=45)
            seen, end = [], time.time() + 4
            while time.time() < end:
                sizes = sorted((w['id'], w['columns']) for w in self.st()['wins'].values())
                if not seen or seen[-1] != sizes:
                    seen.append(sizes)
                time.sleep(0.05)
            self.assertLessEqual(len(seen), 3)      # as it was, scaled by kitty, laid out
        finally:
            alley.kc('set-user-vars', match=f"id:{editor['id']}", var=[f'cell={cell}'])

    def test_9x_a_pane_resized_by_hand_stays_so(self):
        # kitty's resize, as dragging a border or its resizing mode does: the
        # keeper leaves it; ctrl+shift+0 (alley --layout) puts it back
        ai = alley.find(self.st(), 'ai')[0]
        alley.kc('resize-window', match=f"id:{ai['id']}", increment=-12, axis='horizontal')
        time.sleep(0.5)
        moved = alley.find(self.st(), 'ai')[0]['columns']
        self.assertLess(moved, ai['columns'] - 6)
        time.sleep(1.5)                             # the keeper has looked
        self.assertEqual(alley.find(self.st(), 'ai')[0]['columns'], moved)
        alley.kc('launch', type='background', args=[os.path.join(REPO, 'alley'), '--layout'])
        time.sleep(1.5)
        self.assertAlmostEqual(alley.find(self.st(), 'ai')[0]['columns'], ai['columns'], delta=1)

    def test_9z_a_resized_window_is_laid_out_again(self):
        for cols in (150, 230):                     # narrower, then wider
            alley.kc('resize-os-window', match='var:role=editor', action='resize', unit='cells',
                     width=cols, height=45)
            time.sleep(1.8)
            self.assertAlmostEqual(alley.find(self.st(), 'editor')[0]['columns'], alley.TREE_COLS, delta=1)


@unittest.skipUnless(KITTY and DISPLAY, 'needs kitty 0.42 or later and a display')
class Reopened(unittest.TestCase):
    """Alley opened on a saved session: its panes, their folders,
    conversations and names, and the editor's file as they were; and saved
    again as it runs."""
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
        cls.env = dict(os.environ, XDG_STATE_HOME=os.path.join(d, 'state'), ALLEY_AI='sh', ALLEY_DEBUG='1')
        os.environ['XDG_STATE_HOME'] = cls.env['XDG_STATE_HOME']
        cls.saved = {'ai': [{'cwd': cls.repo, 'sid': cls.SIDS[0], 'name': None, 'column': 1},
                            {'cwd': cls.src, 'sid': cls.SIDS[1], 'name': 'Tools', 'column': 2}],
                     'terms': [cls.repo, cls.src], 'files': [cls.notes]}
        alley.save_session(cls.repo, cls.saved)
        cls.kitty = subprocess.Popen([os.path.join(REPO, 'alley'), cls.repo], env=cls.env,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.environ['KITTY_LISTEN_ON'] = f'unix:/tmp/alley-{cls.kitty.pid}'
        end = time.time() + 20
        while time.time() < end and len((alley.tab_state() or {}).get('wins', {})) < 5:
            time.sleep(0.2)
        time.sleep(3)

    @classmethod
    def tearDownClass(cls):
        cls.kitty.terminate()
        cls.kitty.wait(10)
        cls.tmp.cleanup()

    def test_1_panes_folders_and_conversations_back(self):
        st = alley.tab_state()
        self.assertEqual(sorted(alley.kind(w) for w in st['wins'].values()),
                         ['ai', 'ai', 'editor', 'term', 'term'])
        ai = alley.find(st, 'ai')
        self.assertEqual([w['user_vars'].get('sid') for w in ai], self.SIDS)
        self.assertEqual(ai[1]['title'], 'Tools')       # named: titled, whatever its program sets
        self.assertEqual([alley.pane_cwd(w) for w in ai], [self.repo, self.src])
        self.assertEqual(alley.pane_cwd(alley.find(st, 'term')[1]), self.src)

    def test_2_the_editors_file_back_the_pane_wide(self):
        st = alley.tab_state()
        self.assertGreater(alley.find(st, 'editor')[0]['columns'], alley.TREE_COLS + 1)
        self.assertIn('plain text notes', alley.kc('get-text', match='var:role=editor').get('data', ''))

    def test_2b_opened_again_it_is_the_same_window(self):
        before = len(alley.tab_state()['wins'])
        again = subprocess.run([os.path.join(REPO, 'alley'), self.repo], env=self.env, timeout=20,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.assertEqual(again.returncode, 0)       # back at once: no second kitty
        time.sleep(1)
        self.assertEqual(len(alley.tab_state()['wins']), before)

    def test_3_saved_again_as_it_runs(self):
        time.sleep(alley.SAVE_EVERY + 2)
        again = alley.load_session(self.repo)
        self.assertEqual((again['ai'], again['terms'], again['files']),
                         (self.saved['ai'], self.saved['terms'], self.saved['files']))


if __name__ == '__main__':
    unittest.main()
