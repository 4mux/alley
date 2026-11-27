-- Alley's panes, all of them nvim's windows (loaded by editor/alley.lua): on
-- the left the tree over a terminal; beside them the window for files; then
-- the AI panes, side by side up to AI_COLUMNS, more under them, filling rows
-- from the left. nvim lays them out (wincmd =): the window for files and
-- each column of AI panes alike in width, a column's AI panes alike in
-- height; the tree and its terminal keep their size. The session (its AI
-- panes and files) is saved here and brought back from what alley.py hands
-- over (ALLEY_RESTORE).
local M = {}

M.alley = vim.env.ALLEY_DIR and (vim.env.ALLEY_DIR .. '/alley')
local TREE_WIDTH = math.max(tonumber(vim.env.ALLEY_TREE_WIDTH) or 40, 20)
local TERM_SHARE = 0.30                -- the terminal's share of the height, under the tree
local AI_PANES = 1                     -- AI panes at the start, unless the session had more
local AI_COLUMNS = 3                   -- AI panes side by side, full height; more go under them
local SAVE_EVERY = 5000                -- ms between saves of the session
local HOME = vim.env.ALLEY_HOME or vim.fn.getcwd()

-- a window's part: the tree (nvim-tree's, by its filetype), the terminal
-- under it, an AI pane, a floating one (a picker), else a window for files
function M.kind(win)
  if vim.bo[vim.api.nvim_win_get_buf(win)].filetype == 'NvimTree' then
    return 'tree'
  end
  if vim.api.nvim_win_get_config(win).relative ~= '' then
    return 'float'
  end
  return vim.w[win].alley or 'files'
end

function M.windows(kind)
  return vim.tbl_filter(function(win) return M.kind(win) == kind end, vim.api.nvim_tabpage_list_wins(0))
end

-- every pane to its size: the tree its width, its terminal its share of the
-- height, the rest shared out alike
function M.layout()
  vim.cmd('wincmd =')
  for _, win in ipairs(M.windows('tree')) do
    vim.api.nvim_win_set_width(win, TREE_WIDTH)
  end
  for _, win in ipairs(M.windows('term')) do
    vim.api.nvim_win_set_height(win, math.floor(vim.o.lines * TERM_SHARE))
  end
end
vim.api.nvim_create_autocmd('VimResized', { callback = M.layout })

-- a terminal's window: no line numbers; typing goes to it whenever it is
-- entered (a click, the keys between windows)
local function as_terminal(win, kind)
  vim.w[win].alley = kind
  vim.wo[win].winfixheight = kind == 'term'
end
-- (looked at once Alley's own moves between windows are done: it passes
-- through terminals, and insert mode would carry over to the window it ends in)
vim.api.nvim_create_autocmd({ 'WinEnter', 'BufWinEnter' }, {
  callback = function()
    vim.schedule(function()
      local kind = M.kind(vim.api.nvim_get_current_win())
      if (kind == 'term' or kind == 'ai') and vim.fn.mode() ~= 't' then
        vim.cmd('startinsert')
      end
    end)
  end,
})

-- cmd run in win, in a terminal, in folder cwd; the window's old buffer, a
-- terminal ended or the empty one a new window gets, goes. on_exit: what to
-- do when cmd ends, given the window showing it then (if one does: a window
-- can give way to another showing the same terminal, as the terminal under
-- the tree does when the window for files opens)
local function run(win, cmd, cwd, on_exit)
  local old = vim.api.nvim_win_get_buf(win)
  local buf = vim.api.nvim_create_buf(false, true)   -- unlisted: no tab
  vim.api.nvim_win_set_buf(win, buf)
  vim.wo[win][0].number = false
  vim.wo[win][0].signcolumn = 'no'
  vim.api.nvim_buf_call(buf, function()
    vim.fn.jobstart(cmd, {
      term = true,
      cwd = cwd,
      on_exit = function()
        vim.schedule(function()
          local now = vim.fn.win_findbuf(buf)[1]
          if on_exit and now then
            on_exit(now)
          end
        end)
      end,
    })
  end)
  if old ~= buf and vim.api.nvim_buf_is_valid(old)
      and (vim.bo[old].buftype == 'terminal' or vim.api.nvim_buf_get_name(old) == '' and not vim.bo[old].modified) then
    vim.api.nvim_buf_delete(old, { force = true })
  end
  return buf
end

-- the terminal under the tree: Alley's shell (alley --shell: the user's, with
-- Alley's prompt), where the panes start; one that exits gives way to a new
-- one. M.followed: the folder it was last sent to (editor/alley.lua, follow)
function M.terminal(win)
  M.followed = HOME
  run(win, M.alley and { M.alley, '--shell' } or { vim.o.shell }, HOME, M.terminal)
end

local function uuid()
  local b = { vim.uv.random(16):byte(1, 16) }
  b[7] = bit.bor(bit.band(b[7], 0x0f), 0x40)   -- version 4, random
  b[9] = bit.bor(bit.band(b[9], 0x3f), 0x80)
  return ('%02x%02x%02x%02x-%02x%02x-%02x%02x-%02x%02x-%02x%02x%02x%02x%02x%02x'):format(unpack(b))
end

-- the AI panes as columns, left to right, each its windows top to bottom
local function columns()
  local by_col = {}
  for _, win in ipairs(M.windows('ai')) do
    local row, col = unpack(vim.api.nvim_win_get_position(win))
    by_col[col] = by_col[col] or {}
    table.insert(by_col[col], { row, win })
  end
  local cols = {}
  for col, wins in pairs(by_col) do
    table.sort(wins, function(a, b) return a[1] < b[1] end)
    table.insert(cols, { col = col, wins = vim.tbl_map(function(w) return w[2] end, wins) })
  end
  table.sort(cols, function(a, b) return a.col < b.col end)
  return vim.tbl_map(function(c) return c.wins end, cols)
end

-- a window for a new AI pane: a column of its own, on the right, while
-- there are fewer than AI_COLUMNS; then under the column with the fewest,
-- the leftmost first
local function ai_window()
  local cols = columns()
  if #cols < AI_COLUMNS then
    vim.cmd('botright vnew')
  else
    local fewest = cols[1]
    for _, col in ipairs(cols) do
      if #col < #fewest then
        fewest = col
      end
    end
    vim.api.nvim_set_current_win(fewest[#fewest])
    vim.cmd('belowright new')
  end
  return vim.api.nvim_get_current_win()
end

-- a new AI pane, in folder cwd, carrying on conversation sid (a new one if
-- none): ALLEY_AI through alley --ai, which resumes claude's conversation; a
-- shell when it exits, the AI again when the shell exits
function M.ai(cwd, sid)
  local from = vim.api.nvim_get_current_win()
  local win = ai_window()
  as_terminal(win, 'ai')
  vim.w[win].alley_sid = sid or uuid()
  vim.w[win].alley_cwd = cwd or HOME
  local alley = vim.fn.shellescape(M.alley or 'alley')
  run(win, { 'sh', '-c', ('while :; do %s --ai %s; %s --shell; done'):format(alley, vim.w[win].alley_sid, alley) },
    vim.w[win].alley_cwd)
  M.layout()
  if vim.api.nvim_win_is_valid(from) then
    vim.api.nvim_set_current_win(from)
  end
  return win
end

-- the terminal under the tree, its window made for buf: no line numbers
local function under_tree(tree, buf)
  vim.api.nvim_set_current_win(tree)
  vim.cmd('belowright split')
  local win = vim.api.nvim_get_current_win()
  as_terminal(win, 'term')
  if buf then
    vim.api.nvim_win_set_buf(win, buf)
    vim.wo[win][0].number = false
    vim.wo[win][0].signcolumn = 'no'
  end
  return win
end

-- the window for files: the one there is, else a new one, full height, beside
-- the tree's column; shown only while a file is open (editor/alley.lua,
-- alley_tab_close). nvim splits a window, never a column: so the terminal
-- under the tree steps out of its window for the moment (its shell runs on,
-- its buffer kept), the tree's window is split, and the terminal comes back
-- under the tree, all before nvim draws
function M.files_window()
  local wins = M.windows('files')
  if #wins > 0 then
    return wins[1]
  end
  local tree, term = M.windows('tree')[1], M.windows('term')[1]
  local shell = term and vim.api.nvim_win_get_buf(term)
  if term then
    vim.api.nvim_win_close(term, true)
  end
  vim.api.nvim_set_current_win(tree)
  vim.cmd('rightbelow vnew')
  local win = vim.api.nvim_get_current_win()
  vim.bo.buflisted = false              -- the new window's empty buffer: no tab
  if shell then
    under_tree(tree, shell)
  end
  M.layout()
  vim.api.nvim_set_current_win(win)
  return win
end

-- Alley's keys: close the AI pane in front (never the last; the focus to the
-- one before it), or the file in front (editor/alley.lua, alley_tab_close);
-- nothing in the tree or its terminal. new: another AI pane, in the folder
-- of the one in front. layout: every pane back to its size
function _G.alley_key(action)
  local win = vim.api.nvim_get_current_win()
  local kind = M.kind(win)
  if action == 'new' then
    M.ai(kind == 'ai' and vim.w[win].alley_cwd or HOME)
    vim.api.nvim_set_current_win(M.windows('ai')[#M.windows('ai')])
  elseif action == 'layout' then
    M.layout()
  elseif action == 'close' and kind == 'ai' and #M.windows('ai') > 1 then
    -- the focus to the AI pane before it (or after), not wherever nvim puts it
    local all = vim.iter(columns()):flatten():totable()
    local i = vim.fn.index(all, win) + 1
    local heir = all[i > 1 and i - 1 or 2]
    vim.api.nvim_buf_delete(vim.api.nvim_win_get_buf(win), { force = true })   -- its job too
    M.layout()
    vim.api.nvim_set_current_win(heir)
  elseif action == 'close' and kind == 'files' then
    alley_tab_close(vim.api.nvim_win_get_buf(win))
  end
  return 0
end

-- the keys, nvim's own, from any mode, a terminal's too, so nothing comes
-- between a key and what it does (kitty passes them on: kitty.conf, which
-- also turns macOS's cmd keys into these): close (ctrl+w, ctrl+shift+w), a
-- new AI pane (ctrl+shift+enter), the panes back to their size
-- (ctrl+shift+0), the finder and the search (ctrl+alt+p, ctrl+alt+f, in the
-- workspace's folder: ALLEY_ROOT), between windows (ctrl+alt+arrows)
local MODES = { 'n', 'i', 't', 'v' }
local function key(lhs, rhs)
  vim.keymap.set(MODES, lhs, rhs, { nowait = true })
end
key('<C-w>', function() alley_key('close') end)
key('<C-S-w>', function() alley_key('close') end)
key('<C-S-CR>', function() alley_key('new') end)
key('<C-S-0>', function() alley_key('layout') end)
for lhs, what in pairs({ ['<C-A-p>'] = 'find', ['<C-A-f>'] = 'search' }) do
  key(lhs, function()
    vim.cmd('stopinsert')
    alley_pick(what, vim.env.ALLEY_ROOT or vim.fn.getcwd())
  end)
end
for lhs, dir in pairs({ Left = 'h', Down = 'j', Up = 'k', Right = 'l' }) do
  key('<C-A-' .. lhs .. '>', '<Cmd>wincmd ' .. dir .. '<CR>')
end

-- the session: its AI panes (folder, conversation) and its files, the one in
-- front first, saved every SAVE_EVERY ms and on leaving, written whole (a
-- temporary file, renamed), for alley.py (load_session) to read back
local restored = false
local function save()
  if not restored or not vim.env.ALLEY_SESSION then
    return
  end
  local files, seen = {}, {}
  local function add(path)
    if path ~= '' and not seen[path] and vim.fn.filereadable(path) == 1 then
      seen[path] = true
      table.insert(files, path)
    end
  end
  local front = M.windows('files')[1]
  if front then
    add(vim.api.nvim_buf_get_name(vim.api.nvim_win_get_buf(front)))
  end
  for _, info in ipairs(vim.fn.getbufinfo({ buflisted = 1 })) do
    add(info.name)
  end
  local ai = {}
  for _, col in ipairs(columns()) do
    for _, win in ipairs(col) do
      table.insert(ai, { cwd = vim.w[win].alley_cwd, sid = vim.w[win].alley_sid })
    end
  end
  local path = vim.env.ALLEY_SESSION
  vim.fn.mkdir(vim.fs.dirname(path), 'p')
  local tmp = path .. '.' .. vim.fn.getpid()
  if vim.fn.writefile({ vim.json.encode({ ai = ai, files = files, target = vim.env.ALLEY_TARGET }) }, tmp) == 0 then
    vim.uv.fs_rename(tmp, path)
  end
end
vim.uv.new_timer():start(SAVE_EVERY, SAVE_EVERY, vim.schedule_wrap(save))
vim.api.nvim_create_autocmd('VimLeavePre', { callback = save })

-- the panes laid down, from the tree's window: its terminal under it, the AI
-- panes the session had (or AI_PANES), its files (their window beside the
-- tree), the first asked for in front
function M.open(tree_win)
  local saved = vim.json.decode(vim.env.ALLEY_RESTORE or '{}') or {}
  M.terminal(under_tree(tree_win))
  vim.api.nvim_set_current_win(tree_win)
  local ais = saved.ai or {}
  for i = 1, math.max(#ais, AI_PANES) do
    local a = ais[i] or {}
    M.ai(a.cwd ~= vim.NIL and a.cwd or nil, a.sid ~= vim.NIL and a.sid or nil)
  end
  local files = saved.files or {}
  if saved.first and saved.first ~= vim.NIL then
    table.insert(files, 1, saved.first)
  end
  for i = #files, 1, -1 do                 -- the first opened last: in front
    alley_edit(files[i], 0)
  end
  for _, info in ipairs(vim.fn.getbufinfo({ buflisted = 1 })) do
    if info.name == '' and info.changed == 0 and #info.windows == 0 then
      vim.api.nvim_buf_delete(info.bufnr, {})   -- nvim's first, empty, which the tree replaced
    end
  end
  M.layout()
  vim.api.nvim_set_current_win(tree_win)
  restored = true
end

return M
