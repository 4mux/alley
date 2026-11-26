#!/bin/sh
# install.sh [PREFIX]: make this machine ready for Alley (docs/usage.md#install).
#   1. kitty, if missing, by kitty's own installer
#   2. `alley` linked into PREFIX/bin (default ~/.local/bin), and that folder put
#      on PATH in the shell's startup file if it is not there yet
#   3. the optional tools Alley uses, listed found or missing
# POSIX sh, Linux and macOS; run again at will, it changes only what is missing.
set -e
here=$(cd "$(dirname "$0")" && pwd -P)
bin=${1:-$HOME/.local}/bin

has_kitty() {
  command -v kitty >/dev/null 2>&1 || [ -x "$HOME/.local/kitty.app/bin/kitty" ] ||
    [ -x /Applications/kitty.app/Contents/MacOS/kitty ]
}
if has_kitty; then
  echo "kitty: found"
else
  echo "kitty: installing (https://sw.kovidgoyal.net/kitty/binary/)"
  curl -fsSL https://sw.kovidgoyal.net/kitty/installer.sh | sh /dev/stdin launch=n
fi

mkdir -p "$bin"
ln -sf "$here/alley" "$bin/alley"
echo "alley: $bin/alley"

case ":$PATH:" in
  *":$bin:"*) ;;
  *)
    case ${SHELL##*/} in
      zsh) rc=$HOME/.zshrc ;;
      bash) if [ "$(uname)" = Darwin ]; then rc=$HOME/.bash_profile; else rc=$HOME/.bashrc; fi ;;
      *) rc=$HOME/.profile ;;
    esac
    line="export PATH=\"$bin:\$PATH\"  # alley"
    grep -qxF "$line" "$rc" 2>/dev/null || printf '\n%s\n' "$line" >> "$rc"
    echo "PATH: $bin added in $rc; open a new shell, or: . $rc"
    ;;
esac

echo "optional (docs/usage.md#what-it-uses):"
for tool in python3 nvim vim git "${ALLEY_AI:-claude}"; do
  if command -v "$tool" >/dev/null 2>&1; then echo "  $tool: found"; else echo "  $tool: missing"; fi
done
