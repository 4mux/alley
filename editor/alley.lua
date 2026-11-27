-- Alley in nvim, loaded by editor/init.lua: the tree, the open files as tabs,
-- and the language servers.

-- the tree (nvim-tree), on the left of Alley's nvim, which follows the file
-- in front. Alone while no file is open, when Alley keeps the pane narrow; a
-- file opens in a window beside it, Alley widening the pane first, and the
-- last one closed narrows it again (alley --layout wide|narrow).
local alley = vim.env.ALLEY_DIR and (vim.env.ALLEY_DIR .. '/alley')
-- the narrow pane's columns but its edge (alley.py, TREE_COLS: ALLEY_TREE_WIDTH)
local TREE_WIDTH = (tonumber(vim.env.ALLEY_TREE_WIDTH) or 40) - 1
local IMAGES = { png = 1, jpg = 1, jpeg = 1, gif = 1, webp = 1, bmp = 1, tif = 1, tiff = 1 }

local function pane(wide)
  if alley then
    vim.fn.system({ alley, '--layout', wide and 'wide' or 'narrow' })
  end
end

local function is_tree(win)
  return vim.bo[vim.api.nvim_win_get_buf(win)].filetype == 'NvimTree'
end

local function is_term(win)            -- the terminal under the tree
  return vim.w[win].alley_term == true
end

-- the windows for files: not the tree, its terminal, or a floating one (a picker)
local function editor_windows()
  return vim.tbl_filter(function(win)
    return not is_tree(win) and not is_term(win) and vim.api.nvim_win_get_config(win).relative == ''
  end, vim.api.nvim_tabpage_list_wins(0))
end

-- the tree its own width, and the terminal under it its share of the
-- height, as nvim shares the room out anew (a window opened, the pane
-- wider or narrower)
local TERM_SHARE = 0.30
local function tree_width()
  for _, win in ipairs(vim.api.nvim_tabpage_list_wins(0)) do
    if is_tree(win) and #editor_windows() > 0 then
      vim.api.nvim_win_set_width(win, TREE_WIDTH)
    elseif is_term(win) then
      vim.api.nvim_win_set_height(win, math.floor(vim.o.lines * TERM_SHARE))
    end
  end
end
vim.api.nvim_create_autocmd('VimResized', { callback = tree_width })

-- the terminal: Alley's shell (alley --shell: the user's, with Alley's
-- prompt), where the panes start (ALLEY_HOME); one that exits gives way to a
-- new one. Not a file: no tab, and the close key leaves it be
local followed                         -- the folder the terminal was last sent to (follow)
local function terminal(win)
  local old = vim.api.nvim_win_get_buf(win)
  followed = vim.env.ALLEY_HOME or vim.fn.getcwd()
  local buf = vim.api.nvim_create_buf(false, true)
  vim.api.nvim_win_set_buf(win, buf)
  vim.wo[win][0].number = false         -- no line numbers in a terminal
  vim.wo[win][0].signcolumn = 'no'
  vim.api.nvim_buf_call(buf, function()
    vim.fn.jobstart(alley and { alley, '--shell' } or { vim.o.shell }, {
      term = true,
      cwd = followed,
      on_exit = function()
        vim.schedule(function()
          if vim.api.nvim_win_is_valid(win) and vim.api.nvim_win_get_buf(win) == buf then
            terminal(win)
          end
        end)
      end,
    })
  end)
  if vim.api.nvim_buf_is_valid(old) and vim.bo[old].buftype == 'terminal' then
    vim.api.nvim_buf_delete(old, { force = true })
  end
end

-- the terminal under the tree, the cursor left in the tree
local function under_tree(tree_win)
  vim.api.nvim_set_current_win(tree_win)
  vim.cmd('belowright split')
  local win = vim.api.nvim_get_current_win()
  vim.w[win].alley_term = true
  vim.wo[win].winfixheight = true
  terminal(win)
  tree_width()
  vim.api.nvim_set_current_win(tree_win)
end

-- in the terminal, typing goes to it
vim.api.nvim_create_autocmd('WinEnter', {
  callback = function()
    if is_term(vim.api.nvim_get_current_win()) then
      vim.cmd('startinsert')
    end
  end,
})

-- a window to open a file in: one there is, else a new one beside the tree,
-- the pane widened first, and nvim given the moment to see it wider
local function editor_window()
  local wins = editor_windows()
  if #wins > 0 then
    return wins[1]
  end
  pane(true)
  -- looked at often: until the split, the tree is alone in the wider pane
  vim.wait(1000, function() return vim.o.columns > TREE_WIDTH + 10 end, 5)
  vim.cmd('botright vnew')
  tree_width()
  vim.cmd('redraw')                     -- the panes as they will be, before a slow file loads
  return vim.api.nvim_get_current_win()
end

-- path opened in a window for files, at line if given (an image too: see
-- below). Everything that opens a file comes here: the tree, the finder, the
-- search, Alley itself (alley.py, open_file)
function _G.alley_edit(path, line)
  path = vim.uv.fs_realpath(path) or path   -- from a workspace's links, the file itself
  vim.api.nvim_set_current_win(editor_window())
  vim.cmd('edit ' .. vim.fn.fnameescape(path))
  if line and line > 0 then
    vim.api.nvim_win_set_cursor(0, { line, 0 })
    vim.cmd('normal! zz')
  end
  return 0
end

-- an image, shown in its window as a file is, drawn by kitty: kitty's icat
-- sends the image and gives the cells that show it (kitty's Unicode
-- placeholders: a character, its row and column, coloured with the image's
-- id); nvim hands the image on to kitty (nvim_ui_send) and puts those cells in
-- the buffer, so the image hides and comes back with them. Drawn again, fitted
-- to its window, when the window changes size
local KITTEN = vim.env.ALLEY_KITTEN or 'kitten'
local CW, CH = (vim.env.ALLEY_CELL or ''):match('^(%d+)x(%d+)$')
CW, CH = tonumber(CW) or 10, tonumber(CH) or 20     -- the cell in pixels (alley.py, measure_cell)
local SHOWN = vim.api.nvim_create_namespace('alley-image')
local IMAGE_ID = 0xA11000               -- plus the buffer: its own image in kitty

local function draw(buf, win)
  local w, h = vim.api.nvim_win_get_width(win), vim.api.nvim_win_get_height(win)
  local ok, done = pcall(function()
    return vim.system({ KITTEN, 'icat', '--stdin=no', '--unicode-placeholder', '--transfer-mode=stream',
      '--scale-up', '--image-id=' .. (IMAGE_ID + buf), ('--use-window-size=%d,%d,%d,%d'):format(w, h, w * CW, h * CH),
      ('--place=%dx%d@0x0'):format(w, h), vim.api.nvim_buf_get_name(buf) }, { text = true }):wait()
  end)
  local out = ok and done.code == 0 and done.stdout or ''
  local send = table.concat(vim.iter(out:gmatch('\27_G.-\27\\')):totable())   -- the image, maybe in parts
  local r, g, b = out:match('\27%[38:2:(%d+):(%d+):(%d+)m')
  -- the cells, a row a line: each centred by a move right, the other codes
  -- (the colour, the cursor's moves) dropped
  local cells = out:gsub('\27_G.-\27\\', '')
    :gsub('\27%[(%d+)C', function(n) return (' '):rep(tonumber(n)) end)
    :gsub('\27%[[%d;:]*%a', ''):gsub('\27[78]', ''):gsub('\r', '')
  local lines = vim.split(cells, '\n', { trimempty = true })
  if not vim.api.nvim_ui_send then        -- nvim 0.12 and later
    send, lines = '', { 'images need nvim 0.12: make install' }
  elseif send == '' or not r or #lines == 0 then
    lines = { 'kitty cannot show this image' }
  end
  vim.bo[buf].modifiable = true
  vim.api.nvim_buf_set_lines(buf, 0, -1, false, lines)
  vim.bo[buf].modifiable = false
  vim.bo[buf].modified = false
  vim.api.nvim_buf_clear_namespace(buf, SHOWN, 0, -1)
  if send ~= '' and r then
    vim.api.nvim_ui_send(send)
    vim.api.nvim_set_hl(0, 'AlleyImage' .. buf, { fg = ('#%02x%02x%02x'):format(r, g, b) })
    vim.api.nvim_buf_set_extmark(buf, SHOWN, 0, 0, { end_row = #lines, hl_group = 'AlleyImage' .. buf })
  end
end

local IMAGE_FILES = {}
for ext in pairs(IMAGES) do
  table.insert(IMAGE_FILES, '*.' .. ext)
  table.insert(IMAGE_FILES, '*.' .. ext:upper())
end
vim.api.nvim_create_autocmd('BufReadCmd', {
  pattern = IMAGE_FILES,
  callback = function(args)
    vim.bo[args.buf].buftype = 'nofile'   -- nothing to write
    vim.bo[args.buf].swapfile = false
    draw(args.buf, vim.api.nvim_get_current_win())
  end,
})
vim.api.nvim_create_autocmd('BufWinEnter', { pattern = IMAGE_FILES, command = 'setlocal nonumber signcolumn=no' })
vim.api.nvim_create_autocmd('WinResized', {
  callback = function()
    for _, win in ipairs(vim.v.event.windows) do
      local buf = vim.api.nvim_win_is_valid(win) and vim.api.nvim_win_get_buf(win)
      if buf and vim.api.nvim_buf_get_extmarks(buf, SHOWN, 0, -1, { limit = 1 })[1] then
        draw(buf, win)
      end
    end
  end,
})
vim.api.nvim_create_autocmd('BufDelete', {
  pattern = IMAGE_FILES,
  callback = function(args)                -- closed: kitty lets the image go
    vim.api.nvim_ui_send(('\27_Ga=d,d=I,i=%d,q=2\27\\'):format(IMAGE_ID + args.buf))
  end,
})

-- whether a file shows beside the tree: Alley keeps the pane wide (alley.py, layout)
function _G.alley_wide()
  return #editor_windows() > 0 and 1 or 0
end

-- the window for files closed, by :q or otherwise: the tree alone, the pane
-- narrow. A floating one (a picker) is no window for files: its closing, as a
-- file it picked is opening, must not narrow the pane under it
vim.api.nvim_create_autocmd('WinClosed', {
  callback = function(args)
    local win = tonumber(args.match)
    if win and vim.api.nvim_win_is_valid(win) and vim.api.nvim_win_get_config(win).relative ~= '' then
      return
    end
    vim.schedule(function()
      if #editor_windows() == 0 then
        pane(false)
      end
    end)
  end,
})

-- what the tree hides (besides dot-files and what git ignores)
local HIDE = { ['.git'] = 1, __pycache__ = 1, node_modules = 1, ['.venv'] = 1,
               ['.mypy_cache'] = 1, ['.pytest_cache'] = 1 }
local function hidden(path)
  return HIDE[vim.fs.basename(path)] == 1
end

local has_tree, tree = pcall(require, 'nvim-tree.api')
if has_tree then
  local has_icons, icons = pcall(require, 'mini.icons')
  if has_icons then
    icons.setup()
    icons.mock_nvim_web_devicons()      -- nvim-tree's icons, from mini.icons
  end
  -- a repository's own folder coloured as a folder holding a change, when it
  -- has one (nvim-tree colours only the folders inside it): git asked in the
  -- background (--no-optional-locks: never taking the index from a git the
  -- user runs), at the folder's first showing and every 5 s, the tree drawn
  -- again when an answer changes
  local dirty = {}                      -- a repository's folder: whether it has changes
  local function ask(top)
    vim.system({ 'git', '-C', top, '--no-optional-locks', 'status', '--porcelain' }, { text = true },
      function(r)
        local now = r.code == 0 and r.stdout ~= ''
        if dirty[top] ~= now then
          dirty[top] = now
          vim.schedule(tree.tree.reload)
        end
      end)
  end
  local Repository = tree.Decorator:extend()
  function Repository:new()
    self.enabled = true
    self.highlight_range = 'name'
    self.icon_placement = 'none'
  end
  function Repository:highlight_group(node)
    local path = node.type ~= 'file' and vim.uv.fs_realpath(node.absolute_path)
    if not path or not vim.uv.fs_stat(path .. '/.git') then
      return nil
    end
    if dirty[path] == nil then
      dirty[path] = false
      ask(path)
    end
    return dirty[path] and 'NvimTreeGitFolderDirtyHL' or nil
  end
  local git = vim.fn.executable('git') == 1
  if git then
    vim.uv.new_timer():start(5000, 5000, vim.schedule_wrap(function()
      for top in pairs(dirty) do
        ask(top)
      end
    end))
  end

  require('nvim-tree').setup({
    view = { width = TREE_WIDTH },
    update_focused_file = { enable = true },
    filters = { dotfiles = true, custom = hidden },
    -- lines joining each entry to its folder. A workspace's folders are links
    -- (alley.py, workspace_tree), drawn as the folders they lead to
    renderer = {
      root_folder_label = ':t',
      indent_markers = { enable = true },
      symlink_destination = false,
      -- a name coloured by git (editor/alley.vim), git's letter at the right
      highlight_git = 'name',
      decorators = vim.list_extend(git and { 'Git', Repository } or { 'Git' },
                                   { 'Open', 'Hidden', 'Modified', 'Bookmark', 'Diagnostics', 'Copied', 'Cut' }),
      icons = {
        git_placement = 'right_align',
        glyphs = {
          folder = { symlink = '\u{e5ff}', symlink_open = '\u{e5fe}' },
          git = { unstaged = 'M', staged = 'A', unmerged = 'U', renamed = 'R',
                  untracked = '?', deleted = 'D', ignored = '!' },
        },
      },
    },
    on_attach = function(buf)
      tree.config.mappings.default_on_attach(buf)
      -- a file opens beside the tree, a folder opens or closes; one click is enough
      local function open()
        local node = tree.tree.get_node_under_cursor()
        if node and node.type == 'file' then
          alley_edit(node.absolute_path)
        else
          tree.node.open.edit()
        end
      end
      for _, k in ipairs({ '<CR>', 'o', '<LeftRelease>', '<2-LeftMouse>' }) do
        vim.keymap.set('n', k, open, { buffer = buf, nowait = true })
      end
    end,
  })
  -- the terminal follows the tree's selection, 0.25 s after it stops
  -- moving: to the top of the git repository holding it, looking no higher
  -- than the workspace's folder it is in (ALLEY_FOLDERS; a folder's own:
  -- nvim's), else to its folder; and only while the shell waits at its
  -- prompt, nothing running under it. Typed in: the line cleared (ctrl-e,
  -- space, ctrl-u: bash rings at ctrl-u on an empty line), the cd, a space
  -- before it keeping it out of the shell's history, then ctrl-l, which
  -- clears the screen
  local FOLDERS = vim.split(vim.env.ALLEY_FOLDERS or '', '\n', { trimempty = true })
  local function follow()
    local node = tree.tree.get_node_under_cursor()
    local win = vim.tbl_filter(is_term, vim.api.nvim_tabpage_list_wins(0))[1]
    if not node or not node.absolute_path or not win then
      return
    end
    local path = vim.uv.fs_realpath(node.absolute_path)   -- a workspace's links, followed
    local folder = node.type == 'file' and vim.fs.dirname(path) or path
    local limit = #FOLDERS == 0 and vim.fn.getcwd() or nil
    for _, f in ipairs(FOLDERS) do
      if folder == f or vim.startswith(folder, f .. '/') then
        limit = f
      end
    end
    if not limit then
      return                               -- the workspace's own name: nowhere to go
    end
    local git = vim.fs.find('.git', { upward = true, path = folder, stop = vim.fs.dirname(limit) })[1]
    local to = git and vim.fs.dirname(git) or folder
    local buf = vim.api.nvim_win_get_buf(win)
    local ok, pid = pcall(vim.fn.jobpid, vim.bo[buf].channel)
    if not ok or to == followed or #vim.api.nvim_get_proc_children(pid) > 0 then
      return
    end
    followed = to
    vim.api.nvim_chan_send(vim.bo[buf].channel, "\5 \21 cd -- '" .. to:gsub("'", "'\\''") .. "'\r\12")
  end
  local settle = vim.uv.new_timer()
  vim.api.nvim_create_autocmd('CursorMoved', {
    callback = function(args)
      if vim.bo[args.buf].filetype == 'NvimTree' then
        settle:start(250, 0, vim.schedule_wrap(follow))
      end
    end,
  })

  -- no ~ down the tree's empty rows
  -- (nvim-tree fills its window without autocommands: its own event)
  tree.events.subscribe(tree.events.Event.TreeOpen, function()
    local win = tree.tree.winid()
    if win then
      vim.wo[win].fillchars = 'eob: '
    end
  end)

  -- started on nothing (Alley's editor pane: its keeper opens the files) the
  -- tree is the window; on files, it opens beside them, the first in front
  vim.api.nvim_create_autocmd('VimEnter', {
    callback = function()
      if vim.fn.argc() == 0 then
        tree.tree.open({ current_window = true })
        under_tree(vim.api.nvim_get_current_win())
      else
        tree.tree.open()
        vim.cmd('wincmd p')
      end
    end,
  })
else
  -- no tree (Alley updated, make install not run again): said where the tree
  -- would be, in the pane itself, as a message would be wiped by its resizes
  vim.api.nvim_create_autocmd('VimEnter', {
    callback = function()
      if vim.fn.argc() == 0 then
        local buf = vim.api.nvim_get_current_buf()
        vim.bo[buf].buftype = 'nofile'
        vim.bo[buf].bufhidden = 'wipe'
        vim.api.nvim_buf_set_lines(buf, 0, -1, false, { 'No tree: Alley needs', 'make install again.' })
        vim.bo[buf].modifiable = false
      end
    end,
  })
end

-- tabs: the open files along the top, the one in front lit, ● on one with
-- changes not saved; a click on a tab goes to it, on its × closes it (the
-- last one, the tree alone); ctrl+pageup, ctrl+pagedown go to the one before,
-- after
do
  local function files()
    return vim.tbl_filter(function(buf)
      return vim.bo[buf].buflisted and vim.api.nvim_buf_get_name(buf) ~= ''
    end, vim.api.nvim_list_bufs())
  end

  -- a file's name, with its folder where two open files share the name
  local function label(buf, all)
    local path = vim.api.nvim_buf_get_name(buf)
    local name = vim.fn.fnamemodify(path, ':t')
    for _, other in ipairs(all) do
      if other ~= buf and vim.fn.fnamemodify(vim.api.nvim_buf_get_name(other), ':t') == name then
        return vim.fn.fnamemodify(path, ':h:t') .. '/' .. name
      end
    end
    return name
  end

  function _G.alley_tabs()
    local all, here, out = files(), vim.api.nvim_get_current_buf(), {}
    for _, buf in ipairs(all) do
      local text = label(buf, all):gsub('%%', '%%%%') .. (vim.bo[buf].modified and ' ●' or '')
      out[#out + 1] = (buf == here and '%#TabLineSel#' or '%#TabLine#')
        .. '%' .. buf .. '@v:lua.alley_tab_go@ ' .. text .. ' %X'
        .. '%' .. buf .. '@v:lua.alley_tab_close@× %X'
    end
    return table.concat(out) .. '%#TabLineFill#'
  end

  function _G.alley_tab_go(buf)
    vim.api.nvim_set_current_buf(buf)
  end

  function _G.alley_tab_close(buf)
    if vim.bo[buf].buftype == 'terminal' then  -- the terminal: no file, nothing to close
      return
    end
    if not vim.tbl_contains(files(), buf) then   -- the tree in front: the file beside it
      local win = editor_windows()[1]
      if not win or not vim.tbl_contains(files(), vim.api.nvim_win_get_buf(win)) then
        return
      end
      buf = vim.api.nvim_win_get_buf(win)
    end
    if vim.bo[buf].modified then        -- asked first: saved, dropped, or kept open
      local name = vim.fn.fnamemodify(vim.api.nvim_buf_get_name(buf), ':t')
      local answer = vim.fn.confirm('Save changes to ' .. name .. '?', '&Yes\n&No\n&Cancel')
      if answer == 1 then
        vim.api.nvim_buf_call(buf, function() vim.cmd('write') end)
      elseif answer ~= 2 then
        return
      end
    end
    -- its window shows another open file first, so it stays; the last one
    -- gone, its window goes too: the tree alone, the pane narrow. Narrowed
    -- first, the window closed before nvim takes in its new size, so it
    -- draws the tree once, narrow, never alone in the wide pane
    local others = vim.tbl_filter(function(b) return b ~= buf end, files())
    if #others == 0 then
      pane(false)
    end
    for _, win in ipairs(vim.fn.win_findbuf(buf)) do
      if #others > 0 then
        vim.api.nvim_win_set_buf(win, others[#others])
      end
    end
    vim.cmd('bdelete! ' .. buf)
    if #others == 0 then
      for _, win in ipairs(editor_windows()) do
        pcall(vim.api.nvim_win_close, win, false)
      end
    end
  end

  vim.o.showtabline = 2
  vim.o.tabline = '%!v:lua.alley_tabs()'
  for key, go in pairs({ ['<C-PageUp>'] = 'bprevious', ['<C-PageDown>'] = 'bnext' }) do
    vim.keymap.set({ 'n', 'i', 'v' }, key, '<Cmd>' .. go .. '<CR>')
  end
end

-- the language servers: nvim-lspconfig's settings for them (make install),
-- each enabled where its program is installed; Python's, jedi-language-server,
-- on PATH or in Alley's own environment (make install), set here, so it serves
-- without nvim-lspconfig too. Where one serves: ctrl+click or gd goes to the
-- definition, ctrl+o comes back, and ctrl+hover underlines a name that has
-- one (as VS Code's cmd does; terminals tell programs of shift, alt and ctrl
-- only). nvim 0.11.3 and later (vim.lsp.config).
if vim.fn.has('nvim-0.11.3') == 0 then
  return
end

local SERVERS = { 'jedi_language_server', 'clangd', 'rust_analyzer', 'gopls', 'ts_ls', 'lua_ls', 'bashls' }

local data = vim.env.XDG_DATA_HOME or (vim.env.HOME .. '/.local/share')
local jedi = vim.fn.exepath('jedi-language-server')
if jedi == '' then
  jedi = data .. '/alley/venv/bin/jedi-language-server'
end

-- the project's own python, so that what it has installed is found too
local function environment(dir)
  for _, venv in ipairs({ vim.env.VIRTUAL_ENV, dir and dir .. '/.venv', dir and dir .. '/venv' }) do
    if venv and vim.fn.executable(venv .. '/bin/python') == 1 then
      return venv .. '/bin/python'
    end
  end
end

vim.lsp.config('jedi_language_server', {
  cmd = { jedi },
  filetypes = { 'python' },
  root_markers = { '.git', 'pyproject.toml', 'setup.py', 'setup.cfg' },
  before_init = function(params, config)
    params.initializationOptions = { workspace = { environmentPath = environment(config.root_dir) } }
  end,
})
for _, name in ipairs(SERVERS) do
  local cmd = (vim.lsp.config[name] or {}).cmd
  if type(cmd) == 'table' and vim.fn.executable(cmd[1]) == 1 then
    vim.lsp.enable(name)
  end
end

local function goes_to_definitions(buf)
  return #vim.lsp.get_clients({ bufnr = buf, method = 'textDocument/definition' }) > 0
end

-- ctrl+hover: the name under the mouse underlined, as a link, when it has a
-- definition to go to; moving without ctrl takes the underline away
local hover = vim.api.nvim_create_namespace('alley-hover')
local asked, shown                      -- the name asked about, the one underlined

local function unshow()
  asked = nil
  if shown and vim.api.nvim_buf_is_valid(shown.buf) then
    vim.api.nvim_buf_clear_namespace(shown.buf, hover, 0, -1)
  end
  shown = nil
end

-- the name at line, col (from 1) of buf: where it starts and ends (from 0)
local function name_at(buf, line, col)
  local text = vim.api.nvim_buf_get_lines(buf, line - 1, line, false)[1] or ''
  if not text:sub(col, col):match('[%w_]') then
    return nil
  end
  local first, last = col, col
  while first > 1 and text:sub(first - 1, first - 1):match('[%w_]') do first = first - 1 end
  while text:sub(last + 1, last + 1):match('[%w_]') do last = last + 1 end
  return first - 1, last
end

local function underline_at_mouse()
  local m = vim.fn.getmousepos()
  local buf = m.winid ~= 0 and vim.api.nvim_win_get_buf(m.winid)
  local first, last
  if buf and m.line > 0 and goes_to_definitions(buf) then
    first, last = name_at(buf, m.line, m.column)
  end
  if not first then
    return unshow()
  end
  local name = { buf = buf, line = m.line - 1, first = first, last = last }
  if asked and vim.deep_equal(asked, name) then
    return                              -- still on it
  end
  unshow()
  asked = name
  local params = { textDocument = { uri = vim.uri_from_bufnr(buf) },
                   position = { line = name.line, character = first } }
  vim.lsp.buf_request(buf, 'textDocument/definition', params, function(err, result)
    if asked ~= name or err or not result or vim.tbl_isempty(result) then
      return                            -- moved on meanwhile, or nowhere to go
    end
    vim.api.nvim_buf_set_extmark(buf, hover, name.line, first, { end_col = last, hl_group = 'Underlined' })
    shown = name
  end)
end

vim.api.nvim_create_autocmd('LspAttach', {
  callback = function(args)
    if not goes_to_definitions(args.buf) then
      return
    end
    vim.o.mousemoveevent = true         -- the terminal reports the mouse moving, and ctrl
    local here = { buffer = args.buf }
    vim.keymap.set('n', 'gd', vim.lsp.buf.definition, here)
    vim.keymap.set('n', '<C-LeftMouse>', function()
      unshow()
      return '<LeftMouse><Cmd>lua vim.lsp.buf.definition()<CR>'
    end, { buffer = args.buf, expr = true })
    vim.keymap.set('n', '<C-MouseMove>', underline_at_mouse, here)
    vim.keymap.set('n', '<MouseMove>', unshow, here)
  end,
})
