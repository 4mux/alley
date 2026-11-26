-- Alley's nvim: alley.py (editor_command) starts nvim with this file for its
-- config (-u) and NVIM_APPNAME=alley-nvim, so the user's own nvim (its
-- config, a distribution, its plugins, its history) stays out, and the
-- editor is the same wherever Alley runs. ALLEY_EDITOR, when set, is run as
-- it is instead. make install puts its plugins in its own pack folder
-- (mini.nvim, nvim-lspconfig), where nvim loads them by itself.

local here = vim.fn.fnamemodify(debug.getinfo(1, 'S').source:sub(2), ':h')

vim.o.number = true
vim.cmd('source ' .. vim.fn.fnameescape(here .. '/alley.vim'))   -- the colours

-- the finder and the search (ctrl+alt+p, ctrl+alt+f: alley --pick): the files
-- of the workspace's folder by name, or the lines holding a text, floating
local ok, pick = pcall(require, 'mini.pick')
if ok then
  pick.setup()
end

function _G.alley_pick(what, folder)
  if not ok then
    vim.notify('Alley: no picker in this nvim; make install sets it up', vim.log.levels.WARN)
  elseif what == 'search' then
    -- live as typed with ripgrep or in a git repository; else asked first,
    -- then matched (mini.pick's own fallback, with neither)
    local live = vim.fn.executable('rg') == 1
      or #vim.fs.find('.git', { upward = true, path = folder }) > 0
    pick.builtin[live and 'grep_live' or 'grep']({}, { source = { cwd = folder } })
  else
    pick.builtin.files({}, { source = { cwd = folder } })
  end
end

dofile(here .. '/alley.lua')       -- the tree following, tabs, the language servers
