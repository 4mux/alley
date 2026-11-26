" Alley's colours for nvim and vim, in its theme: Alley's nvim has them
" (editor/init.lua); vim, when the user's vimrc chose no colour scheme
" (alley.py, editor_command).
" Exact colours (termguicolors): the terminal's 16 would turn yellow
" keywords near white.

highlight clear
if exists('syntax_on')
  syntax reset
endif
let g:colors_name = 'alley'

if has('termguicolors')
  if !has('nvim')
    " vim sends exact colours only where it is told how
    let &t_8f = "\<Esc>[38;2;%lu;%lu;%lum"
    let &t_8b = "\<Esc>[48;2;%lu;%lu;%lum"
  endif
  set termguicolors
endif

" the window: the terminal's own background, Alley's text
highlight Normal       guifg=#d0d0d0 guibg=NONE
highlight LineNr       guifg=#6f6f6f guibg=NONE
highlight CursorLineNr guifg=#f2f2f2 guibg=NONE gui=bold
highlight CursorLine   guibg=#2d2d2d gui=NONE
highlight Visual       guibg=#3d3d3d
highlight Search       guifg=#f2f2f2 guibg=#515c6a
highlight IncSearch    guifg=#1e1e1e guibg=#61afef gui=NONE
highlight CurSearch    guifg=#1e1e1e guibg=#61afef
highlight MatchParen   guifg=#f2f2f2 guibg=#3d3d3d gui=bold
highlight StatusLine   guifg=#f2f2f2 guibg=#2d2d2d gui=NONE
highlight StatusLineNC guifg=#6f6f6f guibg=#1e1e1e gui=NONE
highlight VertSplit    guifg=#3d3d3d guibg=NONE gui=NONE
highlight WinSeparator guifg=#3d3d3d guibg=NONE
highlight TabLine      guifg=#6f6f6f guibg=#1e1e1e gui=NONE
highlight TabLineSel   guifg=#f2f2f2 guibg=#2d2d2d gui=NONE
highlight TabLineFill  guibg=#1e1e1e gui=NONE
highlight Pmenu        guifg=#d0d0d0 guibg=#2d2d2d
highlight PmenuSel     guifg=#f2f2f2 guibg=#393939
highlight NonText      guifg=#5a5a5a
highlight SpecialKey   guifg=#5a5a5a
highlight Folded       guifg=#8d8d8d guibg=#252526
highlight SignColumn   guibg=NONE
highlight Directory    guifg=#3ddbd9
highlight Title        guifg=#be95ff gui=bold
highlight ErrorMsg     guifg=#ee5396 guibg=NONE
highlight WarningMsg   guifg=#f0d050
highlight ModeMsg      guifg=#d0d0d0 gui=bold
highlight DiffAdd      guifg=#98c379 guibg=NONE
highlight DiffChange   guifg=#e5c07b guibg=NONE
highlight DiffDelete   guifg=#e06c75 guibg=NONE
highlight DiffText     guifg=#1e1e1e guibg=#e5c07b
" a file's changes on its line numbers (mini.diff), as the tree shows them
highlight MiniDiffSignAdd    guifg=#98c379
highlight MiniDiffSignChange guifg=#3ddbd9
highlight MiniDiffSignDelete guifg=#e06c75
" the tree (nvim-tree): names in the text's colour, the top one bright;
" folders' icons and arrows yellow; lines joining entries to their folders
" there, not in the way; the selected row lit. A name coloured by git: teal
" changed (a folder: holding a change), green staged, grey untracked, red
" deleted or in conflict, blue renamed, dim ignored; its letter at the right
highlight NvimTreeRootFolder        guifg=#f2f2f2 gui=bold
highlight NvimTreeFolderName        guifg=#d0d0d0
highlight NvimTreeOpenedFolderName  guifg=#d0d0d0
highlight NvimTreeEmptyFolderName   guifg=#d0d0d0
highlight NvimTreeSymlinkFolderName guifg=#d0d0d0
highlight NvimTreeFolderIcon        guifg=#dcb67a
highlight NvimTreeFolderArrowClosed guifg=#dcb67a
highlight NvimTreeFolderArrowOpen   guifg=#dcb67a
highlight NvimTreeIndentMarker      guifg=#3c3c3c
highlight NvimTreeCursorLine        guibg=#393939
highlight NvimTreeGitDirtyIcon      guifg=#3ddbd9
highlight NvimTreeGitStagedIcon     guifg=#98c379
highlight NvimTreeGitNewIcon        guifg=#7c8495
highlight NvimTreeGitDeletedIcon    guifg=#e06c75
highlight NvimTreeGitMergeIcon      guifg=#e06c75
highlight NvimTreeGitRenamedIcon    guifg=#61afef
highlight NvimTreeGitIgnoredIcon    guifg=#5c6370

" the terminal under the tree, in kitty's colours (kitty.conf)
let g:terminal_color_0 = '#1e1e1e'
let g:terminal_color_1 = '#ee5396'
let g:terminal_color_2 = '#42be65'
let g:terminal_color_3 = '#f2f2f2'
let g:terminal_color_4 = '#3ddbd9'
let g:terminal_color_5 = '#be95ff'
let g:terminal_color_6 = '#3ddbd9'
let g:terminal_color_7 = '#d0d0d0'
let g:terminal_color_8 = '#4b4b4b'
let g:terminal_color_9 = '#f175ab'
let g:terminal_color_10 = '#67cb83'
let g:terminal_color_11 = '#f4f4f4'
let g:terminal_color_12 = '#63e2e0'
let g:terminal_color_13 = '#cbaaff'
let g:terminal_color_14 = '#63e2e0'
let g:terminal_color_15 = '#d9d9d9'

" the code
highlight Comment      guifg=#6f6f6f gui=italic
highlight Constant     guifg=#3ddbd9
highlight String       guifg=#ce9178
highlight Character    guifg=#ce9178
highlight Number       guifg=#82cfff
highlight Float        guifg=#82cfff
highlight Boolean      guifg=#be95ff
highlight Identifier   guifg=#d0d0d0 gui=NONE
highlight Function     guifg=#dcdcaa
highlight Statement    guifg=#be95ff gui=NONE
highlight Operator     guifg=#78a9ff
highlight PreProc      guifg=#be95ff
highlight Type         guifg=#3ddbd9 gui=NONE
highlight Special      guifg=#d7ba7d
highlight Delimiter    guifg=#d0d0d0
highlight Underlined   guifg=#82cfff gui=underline
highlight Error        guifg=#ee5396 guibg=NONE
highlight Todo         guifg=#1e1e1e guibg=#f0d050 gui=bold
