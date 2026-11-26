-- Alley in nvim, loaded by editor/init.lua: the tree follows the file in
-- front, the open files are tabs, and the language servers.

-- the tree follows: going to another file, by a jump or any other way,
-- selects it there (alley --reveal; files outside the workspace it skips)
local shown_in_tree
vim.api.nvim_create_autocmd('BufEnter', {
  callback = function(args)
    local file = vim.api.nvim_buf_get_name(args.buf)
    if vim.env.ALLEY_DIR and vim.bo[args.buf].buftype == '' and file ~= ''
       and file ~= shown_in_tree and vim.fn.filereadable(file) == 1 then
      shown_in_tree = file
      vim.fn.jobstart({ vim.env.ALLEY_DIR .. '/alley', '--reveal', file })
    end
  end,
})

-- tabs: the open files along the top, the one in front lit, ● on one with
-- changes not saved; a click on a tab goes to it, on its × closes it (the
-- last one, the editor); ctrl+pageup, ctrl+pagedown go to the one before,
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
    if #files() <= 1 then
      vim.cmd('confirm quit')             -- the last one: the editor panel closes
    else
      vim.cmd('confirm bdelete ' .. buf)  -- asks first if it has changes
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
