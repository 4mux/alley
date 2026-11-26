# Alley's terminals, in zsh: Alley points ZDOTDIR here so zsh reads this folder;
# the user's own files come first, from ALLEY_ZDOTDIR. If the user's .zshenv
# moves ZDOTDIR, that is where their files are; zsh must still read ours next.
__alley_here=$ZDOTDIR
[ -f "${ALLEY_ZDOTDIR:-$HOME}/.zshenv" ] && . "${ALLEY_ZDOTDIR:-$HOME}/.zshenv"
if [[ $ZDOTDIR != $__alley_here ]]; then
  export ALLEY_ZDOTDIR=$ZDOTDIR
  ZDOTDIR=$__alley_here
fi
