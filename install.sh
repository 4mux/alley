#!/bin/sh
# install.sh [PREFIX]: make this machine ready for Alley (docs/usage.md#install).
#   1. kitty, if missing or older than 0.42, by kitty's own installer, linked
#      into PREFIX/bin (default ~/.local/bin)
#   2. `alley` linked there too, and that folder put on PATH in the shell's
#      startup file if it is not there yet
#   3. Alley's nvim: the one on PATH if 0.12 or later, else nvim's own
#      release, kept with Alley's; and its plugins (editor/init.lua)
#   4. Python's language server: jedi-language-server, in an environment of
#      Alley's own (editor/alley.lua)
#   5. on Linux, a desktop entry: Alley in the desktop's apps, and its icon
#      on its window where the desktop takes icons from there (GNOME)
#   6. the optional tools Alley uses, listed found or missing
# POSIX sh, Linux and macOS; run again at will, it changes only what is missing.
set -e
here=$(cd "$(dirname "$0")" && pwd -P)
bin=${1:-$HOME/.local}/bin

mkdir -p "$bin"
# kitty 0.42 or later (alley.py, KITTY_MIN): it floats panels
new_enough() {
  set -- $("$1" --version 2>/dev/null | sed -n 's/^kitty \([0-9]*\)\.\([0-9]*\).*/\1 \2/p')
  [ "${1:-0}" -gt 0 ] || [ "${2:-0}" -ge 42 ]
}
kitty=$(command -v kitty || true)
if [ -n "$kitty" ] && new_enough "$kitty"; then
  echo "kitty: found ($kitty)"
else
  echo "kitty: installing the latest${kitty:+, over $kitty} (https://sw.kovidgoyal.net/kitty/binary/)"
  curl -fsSL https://sw.kovidgoyal.net/kitty/installer.sh | sh /dev/stdin launch=n
  # where the installer puts it, linked ahead of any older kitty on PATH
  for app in "$HOME/.local/kitty.app/bin" /Applications/kitty.app/Contents/MacOS; do
    if [ -x "$app/kitty" ]; then
      ln -sf "$app/kitty" "$app/kitten" "$bin/"
      echo "kitty: $bin/kitty"
      break
    fi
  done
fi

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

# Alley's nvim (editor/init.lua): 0.12 or later, as it and its plugins need. The
# nvim on PATH if new enough, else nvim's own release, kept with Alley's (not
# on PATH: the user's own nvim stays as it is)
alley=${XDG_DATA_HOME:-$HOME/.local/share}/alley
nvim_new_enough() {
  set -- $("$1" --version 2>/dev/null |
    sed -n '1s/^NVIM v\([0-9]*\)\.\([0-9]*\)\.\([0-9]*\).*/\1 \2 \3/p')
  [ "${1:-0}" -gt 0 ] || [ "${2:-0}" -ge 12 ]
}
if [ -x "$alley/nvim/bin/nvim" ] && nvim_new_enough "$alley/nvim/bin/nvim"; then
  echo "nvim: found ($alley/nvim/bin/nvim)"
elif command -v nvim >/dev/null 2>&1 && nvim_new_enough nvim; then
  echo "nvim: found ($(command -v nvim))"
else
  case "$(uname)-$(uname -m)" in
    Linux-x86_64) release=nvim-linux-x86_64 ;;
    Linux-aarch64 | Linux-arm64) release=nvim-linux-arm64 ;;
    Darwin-arm64) release=nvim-macos-arm64 ;;
    Darwin-x86_64) release=nvim-macos-x86_64 ;;
    *) release= ;;
  esac
  if [ -n "$release" ]; then
    echo "nvim: installing the latest for Alley (https://github.com/neovim/neovim/releases)"
    mkdir -p "$alley"
    rm -rf "$alley/nvim" "$alley/$release"
    curl -fsSL "https://github.com/neovim/neovim/releases/latest/download/$release.tar.gz" |
      tar -xzf - -C "$alley"
    mv "$alley/$release" "$alley/nvim"
    echo "nvim: $alley/nvim/bin/nvim"
  else
    echo "nvim: none for $(uname) $(uname -m); the editor pane uses vim or vi, with no tree"
  fi
fi

# Alley's nvim plugins, at fixed releases, in its own pack folder, where it
# loads them by itself (NVIM_APPNAME=alley-nvim): mini.nvim for the finder,
# the search, git and icons; nvim-lspconfig for the language servers;
# nvim-tree for the tree
pack=${XDG_DATA_HOME:-$HOME/.local/share}/alley-nvim/site/pack/alley/start
git=$(command -v git || true)
# macOS's /usr/bin/git is a stub until Xcode's tools are installed
if [ "$(uname)" = Darwin ] && [ "$git" = /usr/bin/git ] && ! xcode-select -p >/dev/null 2>&1; then
  git=
fi
plugin() {  # name, repository, release
  if [ "$("$git" -C "$pack/$1" describe --tags 2>/dev/null)" != "$3" ]; then
    rm -rf "${pack:?}/$1"
    "$git" -c advice.detachedHead=false clone -q --depth 1 --branch "$3" "$2" "$pack/$1"
  fi
  echo "nvim plugin: $1 $3"
}
if [ -n "$git" ]; then
  mkdir -p "$pack"
  plugin mini.nvim https://github.com/nvim-mini/mini.nvim v0.18.0
  plugin nvim-lspconfig https://github.com/neovim/nvim-lspconfig v2.13.0
  plugin nvim-tree.lua https://github.com/nvim-tree/nvim-tree.lua nvim-tree-v1.19.0
else
  echo "nvim plugins: off, no git (macOS: xcode-select --install); no finder or search"
fi

# Python's language server (editor/alley.lua): jedi-language-server in an
# environment of Alley's own, so nothing lands in the system's python
venv=$alley/venv
py=$(command -v python3 || true)
# macOS's /usr/bin/python3 is a stub until Xcode's tools are installed
if [ "$(uname)" = Darwin ] && [ "$py" = /usr/bin/python3 ] && ! xcode-select -p >/dev/null 2>&1; then
  py=
fi
if command -v jedi-language-server >/dev/null 2>&1 || [ -x "$venv/bin/jedi-language-server" ]; then
  echo "python go to definition: found"
elif [ -z "$py" ]; then
  echo "python go to definition: off, no python3 (macOS: xcode-select --install)"
elif "$py" -m venv "$venv" >/dev/null 2>&1 && "$venv/bin/pip" install -q --disable-pip-version-check jedi-language-server; then
  echo "python go to definition: $venv/bin/jedi-language-server"
else
  rm -rf "$venv"
  echo "python go to definition: off, python3 makes no environment (Debian, Ubuntu: sudo apt install python3-venv)"
fi

# Linux: Alley among the desktop's apps, its window (kitty --class alley,
# alley.py) known by StartupWMClass, so that it shows Alley's icon
if [ "$(uname)" = Linux ]; then
  apps=${XDG_DATA_HOME:-$HOME/.local/share}/applications
  mkdir -p "$apps"
  cat > "$apps/alley.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Alley
Comment=An IDE of kitty panes: an editor, AI panes, a terminal
Exec=$bin/alley
Icon=$here/icon/kitty.app.png
StartupWMClass=alley
Terminal=false
Categories=Development;IDE;
EOF
  echo "desktop entry: $apps/alley.desktop"
fi

echo "optional (docs/usage.md#what-it-uses):"
for tool in python3 nvim vim git "${ALLEY_AI:-claude}"; do
  if command -v "$tool" >/dev/null 2>&1; then echo "  $tool: found"; else echo "  $tool: missing"; fi
done
