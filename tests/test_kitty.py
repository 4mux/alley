"""Alley in a real kitty: one throwaway window, shells in the AI panes, driven
through its socket and by typing into the tree. Skipped without kitty or a display."""
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)
import alley  # noqa: E402

KITTY = shutil.which('kitty') or next((os.path.expanduser(k) for k in alley.KITTY_PLACES
                                       if os.access(os.path.expanduser(k), os.X_OK)), None)
DISPLAY = sys.platform == 'darwin' or os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')


def png(path, w, h, rgb):
    raw = b''.join(b'\0' + bytes(rgb) * w for _ in range(h))

    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    with open(path, 'wb') as fh:
        fh.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
                 + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))


@unittest.skipUnless(KITTY and DISPLAY, 'needs kitty and a display')
class InKitty(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = cls.d = os.path.realpath(cls.tmp.name)
        os.makedirs(os.path.join(d, 'repo', '.git'))
        os.makedirs(os.path.join(d, 'repo', 'src'))
        with open(os.path.join(d, 'repo', 'src', 'notes.txt'), 'w') as fh:
            fh.write('plain text notes\n')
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


if __name__ == '__main__':
    unittest.main()
