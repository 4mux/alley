# Alley's terminals, in zsh: the user's own ~/.zshrc first, then Alley's
# prompt: the repository's name in cyan, its branch in white, then $. Outside
# a repository, the folder's name. The names are read through variables
# (prompt_subst does not run what they hold); a % in them is doubled.
ZDOTDIR=${ALLEY_ZDOTDIR:-$HOME}         # the user's again, for their .zshrc and any zsh from here
# macOS's /etc/zshrc set HISTFILE while ZDOTDIR was ours: history goes home
[[ $HISTFILE == $__alley_here/* ]] && HISTFILE=$ZDOTDIR/${HISTFILE:t}
[ -f "$ZDOTDIR/.zshrc" ] && . "$ZDOTDIR/.zshrc"

__alley_git=1                           # macOS's /usr/bin/git: a stub until Xcode's tools
if ! command -v git >/dev/null 2>&1; then
  __alley_git=
elif [[ $(uname) == Darwin && $(command -v git) == /usr/bin/git ]] && ! xcode-select -p >/dev/null 2>&1; then
  __alley_git=
fi

__alley_prompt() {
  local top=
  [[ -n $__alley_git ]] && top=$(git rev-parse --show-toplevel 2>/dev/null)
  __alley_branch=
  if [[ -n $top ]]; then
    __alley_name=${top:t}
    __alley_branch=$(git symbolic-ref --short -q HEAD 2>/dev/null || git rev-parse --short HEAD 2>/dev/null)
  else
    __alley_name=${PWD:t}
    __alley_name=${__alley_name:-/}
  fi
  __alley_name=${__alley_name//\%/%%}
  __alley_branch=${__alley_branch//\%/%%}
}
# git's short forms, unless the user's own .zshrc has them: the state; and
# back to the branch's upstream, the work here thrown away
(( $+aliases[gst] )) || alias gst='git status'
(( $+aliases[groh] )) || alias groh='git reset --hard @{u}'

setopt prompt_subst
autoload -Uz add-zsh-hook
add-zsh-hook precmd __alley_prompt
# %6F cyan, %15F white, %f back: colour numbers need no braces, which would
# end the ${...:+...} early
PROMPT='%6F${__alley_name}%f${__alley_branch:+ %15F(${__alley_branch})%f} $ '
