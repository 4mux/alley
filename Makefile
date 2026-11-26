PREFIX ?= $(HOME)/.local
WS ?= $(PWD)
AI ?= claude

.PHONY: help install uninstall run test
help: ## this list
	@awk -F ':.*## ' '/^[a-z]+:.*## /{printf "  make %-10s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

install: ## kitty if missing, `alley` in PREFIX/bin (default ~/.local) and on PATH
	@sh ./install.sh "$(PREFIX)"

uninstall: ## remove the `alley` link from PREFIX/bin
	@rm -f "$(PREFIX)/bin/alley" && echo "removed $(PREFIX)/bin/alley"

run: ## open Alley on WS (default here) in the background, AI in its panes
	@ALLEY_AI="$(AI)" nohup $(CURDIR)/alley "$(WS)" >/dev/null 2>&1 &

test: ## the tests; those driving a real kitty need a display, else they skip
	@./alley --run tests/run.py
