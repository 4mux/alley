-- Alley's nvim: alley.py (editor_command) starts nvim with this file for its
-- config (-u) and NVIM_APPNAME=alley-nvim, so the user's own nvim (its
-- config, a distribution, its plugins, its history) stays out, and the
-- editor is the same wherever Alley runs. make install puts its plugins in
-- its own pack folder (mini.nvim, nvim-lspconfig, nvim-tree.lua), where nvim
-- loads them by itself.

vim.loader.enable()                     -- Lua compiled once and cached: a quicker start
local here = vim.fn.fnamemodify(debug.getinfo(1, 'S').source:sub(2), ':h')

vim.o.number = true
vim.o.laststatus = 3                -- one status line, the window in front's, under all
-- a long message (a question with a whole path in the narrow pane) shown and
-- gone, never nvim stopped at "Press ENTER" for it; :messages keeps them all
vim.o.messagesopt = vim.o.messagesopt:gsub('hit%-enter', 'wait:0')   -- one or the other, never neither
-- no swap files: Alley's files are saved by hand and changed on disk by the AI
-- panes too, and another nvim with a file open (another Alley) is no warning
vim.o.swapfile = false
vim.cmd('source ' .. vim.fn.fnameescape(here .. '/alley.vim'))   -- the colours

-- the finder and the search (ctrl+alt+p, ctrl+alt+f; from another pane, alley
-- --pick): the files of the workspace's folder (ALLEY_ROOT, alley.py:
-- workspace_root) by name, or the lines holding a text, floating
local ok, pick = pcall(require, 'mini.pick')
if ok then
  pick.setup()
end

function _G.alley_pick(what)
  local folder = vim.env.ALLEY_ROOT or vim.fn.getcwd()
  if not ok then
    vim.notify('Alley: no picker in this nvim; make install sets it up', vim.log.levels.WARN)
    return
  end
  -- what is picked opens as any file does (alley_edit: beside the tree, never
  -- in its place); a line found by the search, at its line
  local function choose(item)
    local path, line = item, nil       -- a file; a line found: "path\0line\0col\0text"
    local cut = type(item) == 'string' and item:find('\0', 1, true)
    if cut then
      path, line = item:sub(1, cut - 1), tonumber(item:match('^%d+', cut + 1))
    end
    vim.schedule(function()
      alley_edit(vim.fs.joinpath(folder, path), line)
    end)
  end
  local source = { cwd = folder, choose = choose }
  -- a workspace of several folders (alley.py, workspace_root): folder holds them,
  -- and with ripgrep the finder and the search keep to them
  local listed = vim.split(vim.env.ALLEY_FOLDERS or '', '\n', { trimempty = true })
  local only = {}
  for _, f in ipairs(#listed > 1 and vim.fn.executable('rg') == 1 and listed or {}) do
    table.insert(only, vim.fs.relpath(folder, f))
  end
  if #only > 0 and what == 'search' then
    local globs = vim.tbl_map(function(f) return f .. '/**' end, only)
    pick.builtin.grep_live({ tool = 'rg', globs = globs }, { source = source })
  elseif #only > 0 then
    source.name = 'Files'
    source.show = function(buf, items, query)
      pick.default_show(buf, items, query, { show_icons = true })
    end
    pick.builtin.cli({ command = vim.list_extend({ 'rg', '--files', '--color=never' }, only) }, { source = source })
  elseif what == 'search' then
    -- live as typed with ripgrep or in a git repository; else asked first,
    -- then matched (mini.pick's own fallback, with neither)
    local live = vim.fn.executable('rg') == 1
      or #vim.fs.find('.git', { upward = true, path = folder }) > 0
    pick.builtin[live and 'grep_live' or 'grep']({}, { source = source })
  else
    pick.builtin.files({}, { source = source })
  end
end
-- kitty hands them straight here when the editor has the focus (kitty.conf)
vim.keymap.set({ 'n', 'i', 'v' }, '<C-M-p>', function() alley_pick('find') end)
vim.keymap.set({ 'n', 'i', 'v' }, '<C-M-f>', function() alley_pick('search') end)

-- git, on keys after space g, which a menu lists when space is pressed
-- (mini.clue): the file's changes against what git has staged show on the
-- line numbers as they are made (mini.diff: ]h [h move between them, ghgh
-- stages one, gHgh undoes it); :Git runs git here (mini.git)
local function key(lhs, rhs, desc, modes)
  vim.keymap.set(modes or 'n', lhs, rhs, { desc = desc })
end
local has_diff, diff = pcall(require, 'mini.diff')
if has_diff then
  diff.setup()
  key('<Space>gd', diff.toggle_overlay, 'changes, shown inline')
end
local has_git, git = pcall(require, 'mini.git')
if has_git then
  git.setup()
  key('<Space>gb', '<Cmd>vertical Git blame -- %<CR>', 'who wrote each line')
  key('<Space>gl', git.show_range_history, "this line's history", { 'n', 'x' })
  key('<Space>gh', '<Cmd>Git log --oneline -- %<CR>', "this file's history")
  key('<Space>gp', '<Cmd>Git show HEAD~1:%<CR>', 'this file, one commit ago')
  key('<Space>gs', git.show_at_cursor, 'the commit under the cursor', { 'n', 'x' })
end
local has_clue, clue = pcall(require, 'mini.clue')
if has_clue then
  clue.setup({
    triggers = { { mode = 'n', keys = '<Space>' }, { mode = 'x', keys = '<Space>' } },
    clues = { { mode = 'n', keys = '<Space>g', desc = 'git' }, { mode = 'x', keys = '<Space>g', desc = 'git' } },
    window = { delay = 300 },
  })
end

dofile(here .. '/alley.lua')       -- the tree following, tabs, the language servers
