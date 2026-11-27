PREFIX ?= $(HOME)/.local
WS ?= $(PWD)
AI ?= claude

.PHONY: help install uninstall run test
help: ## this list
	@awk -F ':.*## ' '/^[a-z]+:.*## /{printf "  make %-10s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

install: ## kitty and nvim if missing, nvim's plugins, `alley` in PREFIX/bin (default ~/.local) and on PATH
	@sh ./install.sh "$(PREFIX)"

uninstall: ## remove the `alley` link from PREFIX/bin, its desktop entry, Alley's nvim, its plugins and python environment
	@rm -f "$(PREFIX)/bin/alley" && echo "removed $(PREFIX)/bin/alley"
	@f="$${XDG_DATA_HOME:-$$HOME/.local/share}/applications/alley.desktop"; [ ! -e "$$f" ] || { rm -f "$$f" && echo "removed $$f"; }
	@for d in alley/venv alley/nvim alley-nvim; do \
	  d="$${XDG_DATA_HOME:-$$HOME/.local/share}/$$d"; [ ! -e "$$d" ] || { rm -rf "$$d" && echo "removed $$d"; }; done

run: ## open Alley on WS (default here), AI in its panes
	@ALLEY_AI="$(AI)" ./alley "$(WS)"

test: ## the tests; those driving a real kitty need a display, else they skip
	@./alley --run tests/run.py
