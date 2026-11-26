"""Alley in a real kitty: one throwaway window, shells in the AI panes, driven
through its socket and by typing into the tree. Skipped without kitty or a display."""
import json
import os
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
# Alley's nvim with its plugins (make install): the finder and the search
PICKER = alley.alleys_nvim() and os.path.isdir(os.path.join(
    os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share'),
    'alley-nvim', 'site', 'pack', 'alley', 'start', 'mini.nvim'))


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
            time.sleep(0.2)                 # until the tree is up and has measured
        time.sleep(1)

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

    def quit_editor(self):
        alley.kc('send-text', match=f"id:{alley.find(self.st(), 'viewer')[0]['id']}",
                 data='text:\x1b:qa!\r')
        time.sleep(1.2)

    # tests, in name order
    def test_1_starts_with_tree_ai_and_terminal(self):
        self.assertEqual(self.kinds(), ['ai', 'term', 'tree'])
        tree = self.st()['wins'][1]
        self.assertAlmostEqual(tree['columns'], alley.TREE_COLS, delta=1)

    def test_2_click_in_tree_opens_file_in_one_move(self):
        t = alley.Tree(os.path.join(self.d, 'repo'))
        t.reveal(os.path.join(self.d, 'repo', 'red.png'))
        row = t.sel + 1 + t.HEAD
        click = lambda: alley.kc('send-text', match='var:role=tree', data=f'text:\x1b[<0;5;{row}M')
        self.assertEqual(self.steps(click), 1)
        self.assertIn('viewer', self.kinds())
        self.assertIn('red.png', self.text('viewer'))
        self.assertEqual(self.focused(), 'viewer')

    def test_3_images_swap_and_text_becomes_the_editor(self):
        self.focus('tree')
        alley.open_file(os.path.join(self.d, 'repo', 'blue.png'))
        time.sleep(1)
        self.assertIn('blue.png', self.text('viewer'))
        self.assertEqual(self.focused(), 'viewer')
        self.focus('tree')
        alley.open_file(os.path.join(self.d, 'repo', 'src', 'notes.txt'))
        time.sleep(1.5)
        self.assertEqual(self.kinds().count('viewer'), 1)
        self.assertIn('plain text notes', self.text('viewer'))
        self.assertEqual(self.focused(), 'viewer')

    def test_4_image_over_the_editor_then_back(self):
        self.focus('tree')
        alley.open_file(os.path.join(self.d, 'repo', 'red.png'))
        time.sleep(1.2)
        self.assertIn('overlay', self.kinds())
        self.assertEqual(self.focused(), 'overlay')
        alley.kc('send-text', match='var:role=overlay', data='text:q')
        time.sleep(1)
        self.assertNotIn('overlay', self.kinds())
        self.assertIn('plain text notes', self.text('viewer'))
        self.assertEqual(self.focused(), 'viewer')

    def test_5_editor_quit_in_one_move(self):
        self.assertEqual(self.steps(self.quit_editor, settle=0.3), 1)
        self.assertEqual(self.kinds(), ['ai', 'term', 'tree'])

    def test_6_keys_keep_the_three_panes(self):
        self.focus('tree')
        self.press('close')
        self.press('new')
        self.assertEqual(self.kinds(), ['ai', 'term', 'tree'])
        self.focus('ai')
        self.press('close')
        self.focus('term')
        self.press('close')
        self.assertEqual(self.kinds(), ['ai', 'term', 'tree'])

    def test_7_new_and_close_ai_panes_share_the_row(self):
        self.focus('ai')
        self.assertEqual(self.steps(lambda: self.press('new'), settle=0.2), 1)
        self.press('new')
        cols = [w['columns'] for w in alley.find(self.st(), 'ai')]
        self.assertEqual(len(cols), 3)
        self.assertLessEqual(max(cols) - min(cols), 2)
        self.focus('ai', 1)
        self.press('close')
        self.press('close')
        self.press('close')
        self.assertEqual(self.kinds(), ['ai', 'term', 'tree'])

    def test_8_terminal_follows_to_the_repo_top(self):
        alley.kc('send-text', match='var:role=tree', data='text:gjG')
        time.sleep(1.2)
        self.assertEqual(alley.find(self.st(), 'term')[0]['cwd'], os.path.join(self.d, 'repo'))
        self.assertNotIn('cd --', self.text('term'))       # the screen cleared after it
        if os.path.basename(os.environ.get('SHELL', '')) in ('bash', 'zsh'):
            self.assertIn('repo $', self.text('term'))      # Alley's prompt

    @unittest.skipUnless(PICKER, "needs Alley's nvim and its plugins (make install)")
    def test_9_finder_opens_a_file_selected_in_the_tree(self):
        self.focus('ai')
        self.pick('find')                   # the editor opens, its picker in it
        self.assertIn('viewer', self.kinds())
        alley.kc('send-text', match='var:role=viewer', data='text:notes')
        time.sleep(0.7)
        alley.kc('send-text', match='var:role=viewer', data='text:\r')
        time.sleep(1.5)
        self.assertIn('plain text notes', self.text('viewer'))
        self.assertEqual(self.focused(), 'viewer')
        self.assertIn('notes.txt', self.text('tree'))       # src opened down to it

    @unittest.skipUnless(PICKER, "needs Alley's nvim and its plugins (make install)")
    def test_9b_search_opens_the_file_at_the_line(self):
        self.focus('tree')
        self.pick('search')                 # the editor open: its picker, focused
        self.assertEqual(self.focused(), 'viewer')
        alley.kc('send-text', match='var:role=viewer', data='text:text notes')
        time.sleep(1)
        alley.kc('send-text', match='var:role=viewer', data='text:\r')
        time.sleep(1.5)
        self.assertIn('plain text notes', self.text('viewer'))

    @unittest.skipUnless(shutil.which('nvim') and (shutil.which('jedi-language-server') or os.path.exists(
        os.path.join(os.path.expanduser('~/.local/share'), 'alley', 'venv', 'bin', 'jedi-language-server'))),
        'needs nvim and jedi-language-server (make install)')
    def test_9e_ctrl_hover_underlines_what_has_a_definition(self):
        alley.open_file(os.path.join(self.d, 'repo', 'b.py'))
        time.sleep(4)                       # the language server up
        rows = self.text('viewer').split('\n')
        y = next(i for i, r in enumerate(rows) if r.rstrip().endswith('3 plan()'))
        x = rows[y].index('plan') + 2       # a cell inside the name, counted from 1

        def underlined():
            expr = ("luaeval('#vim.api.nvim_buf_get_extmarks(0, "
                    "vim.api.nvim_create_namespace(\"alley-hover\"), 0, -1, {})')")
            return subprocess.run(['nvim', '--server', alley.nvim_sock(), '--remote-expr', expr],
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True).stdout.strip()
        move = lambda button, x: alley.kc('send-text', match='var:role=viewer',
                                          data=f'text:\x1b[<{button};{x};{y + 1}M')
        move(51, x)                         # the mouse moving, ctrl held
        time.sleep(1.5)
        self.assertEqual(underlined(), '1')
        move(35, x + 1)                     # moving on a cell, ctrl let go (nvim
                                            # takes no move within one cell)
        time.sleep(0.5)
        self.assertEqual(underlined(), '0')

    @unittest.skipUnless(shutil.which('nvim') and (shutil.which('jedi-language-server') or os.path.exists(
        os.path.join(os.path.expanduser('~/.local/share'), 'alley', 'venv', 'bin', 'jedi-language-server'))),
        'needs nvim and jedi-language-server (make install)')
    def test_9f_a_jump_to_another_file_selects_it_in_the_tree(self):
        alley.open_file(os.path.join(self.d, 'repo', 'b.py'))
        time.sleep(4)
        jump = "luaeval('vim.api.nvim_win_set_cursor(0, {3, 0}) or vim.lsp.buf.definition()')"
        subprocess.run(['nvim', '--server', alley.nvim_sock(), '--remote-expr', jump],
                       stdin=subprocess.DEVNULL, capture_output=True)
        time.sleep(2)
        tree = alley.kc('get-text', match='var:role=tree', ansi=True).get('data', '')
        selected = [row for row in tree.split('\n') if '48:2:57:57:57' in row]   # the selection's bar
        self.assertEqual(len(selected), 1)
        self.assertIn('a.py', selected[0])
        tabs = self.text('viewer').split('\n')[0]          # the editor's tabs, along its top
        self.assertIn('b.py ×', tabs)
        self.assertIn('a.py ×', tabs)

    @unittest.skipUnless(shutil.which('nvim'), 'needs nvim')
    def test_9g_close_key_in_the_editor_closes_the_file_in_front(self):
        alley.open_file(os.path.join(self.d, 'repo', 'a.py'))
        time.sleep(1.5)
        alley.open_file(os.path.join(self.d, 'repo', 'b.py'))
        time.sleep(1)
        self.focus('viewer')
        self.press('close')                 # two or more open: the one in front goes
        self.assertIn('viewer', self.kinds())
        tabs = self.text('viewer').split('\n')[0]
        self.assertNotIn('b.py', tabs)
        self.assertIn('a.py', tabs)
        while 'viewer' in self.kinds() and len(self.text('viewer').split('\n')[0].split('×')) > 2:
            self.press('close')             # down to the last one
        self.press('close')                 # the last: the editor, and the panel
        time.sleep(1)
        self.assertNotIn('viewer', self.kinds())

    def test_9z_a_resized_window_is_laid_out_again(self):
        for cols in (150, 230):                     # narrower, then wider
            alley.kc('resize-os-window', match='var:role=tree', action='resize', unit='cells',
                     width=cols, height=45)
            time.sleep(1.5)
            tree = alley.find(self.st(), 'tree')[0]
            self.assertAlmostEqual(tree['columns'], alley.TREE_COLS, delta=1)


@unittest.skipUnless(KITTY and DISPLAY, 'needs kitty 0.42 or later and a display')
class Reopened(unittest.TestCase):
    """Alley opened on a saved session: its panes, their folders and
    conversations, the tree and the editor's file as they were; and saved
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
        cls.saved = {'tree': {'open': [cls.src], 'sel': cls.notes, 'dots': False},
                     'ai': [{'cwd': cls.repo, 'sid': cls.SIDS[0]}, {'cwd': cls.src, 'sid': cls.SIDS[1]}],
                     'terms': [cls.repo, cls.src], 'files': [cls.notes]}
        alley.save_session(cls.repo, cls.saved)
        cls.kitty = subprocess.Popen([os.path.join(REPO, 'alley'), cls.repo], env=cls.env,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.environ['KITTY_LISTEN_ON'] = f'unix:/tmp/alley-{cls.kitty.pid}'
        end = time.time() + 20
        while time.time() < end and len((alley.tab_state() or {}).get('wins', {})) < 6:
            time.sleep(0.2)
        time.sleep(1.5)

    @classmethod
    def tearDownClass(cls):
        cls.kitty.terminate()
        cls.kitty.wait(10)
        cls.tmp.cleanup()

    def test_1_panes_folders_and_conversations_back(self):
        st = alley.tab_state()
        self.assertEqual(sorted(alley.kind(w) for w in st['wins'].values()),
                         ['ai', 'ai', 'term', 'term', 'tree', 'viewer'])
        ai = alley.find(st, 'ai')
        self.assertEqual([w['user_vars'].get('sid') for w in ai], self.SIDS)
        self.assertEqual([alley.pane_cwd(w) for w in ai], [self.repo, self.src])
        self.assertEqual(alley.pane_cwd(alley.find(st, 'term')[1]), self.src)
        # the editor beside the tree with both rows split: the tree keeps its width
        self.assertAlmostEqual(alley.find(st, 'tree')[0]['columns'], alley.TREE_COLS, delta=1)

    def test_2_tree_and_editor_back(self):
        st = alley.tab_state()
        text = lambda k: alley.kc('get-text', match=f"id:{alley.find(st, k)[0]['id']}").get('data', '')
        self.assertIn('notes.txt', text('tree'))            # src open
        self.assertIn('plain text notes', text('viewer'))

    def test_3_saved_again_as_it_runs(self):
        time.sleep(alley.SAVE_EVERY + 2)
        again = alley.load_session(self.repo)
        self.assertEqual((again['ai'], again['terms'], again['files']),
                         (self.saved['ai'], self.saved['terms'], self.saved['files']))
        self.assertEqual(again['tree']['sel'], self.notes)
        self.assertIn(self.src, again['tree']['open'])


if __name__ == '__main__':
    unittest.main()
