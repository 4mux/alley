"""Alley's logic, without kitty: targets, workspace files, the tree, keys, layout plans."""
import json
import os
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


class Keys(unittest.TestCase):
    def test_terminal_input(self):
        data = 'j\x1b[A\x1b[6~\x1bOH\r\x1b[<0;5;7M\x1b[<0;5;7m\x1b[<65;1;1M\x1b'
        self.assertEqual(alley.keys_in(data), ['j', 'up', 'pgdn', 'home', 'enter',
                                               ('mouse', 0, 7), ('mouse', 65, 1), '\x1b'])


class ViEscape(unittest.TestCase):
    def test_what_vi_would_expand(self):
        self.assertEqual(alley.vi_escape('/a b/%#|x'), r'/a\ b/\%\#\|x')
        self.assertEqual(alley.vi_escape('/plain/f.c'), '/plain/f.c')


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
