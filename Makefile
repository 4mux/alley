# make run                    Alley on the folder make is run from
# make run WS=~/work.json     a workspace file (VS Code style: folders, name, path)
# make run WS=~/code          another folder
# make run AI=bash            shells in place of claude
# Linux and macOS (nohup, not setsid: macOS has no setsid).
WS ?= $(PWD)
AI ?= claude

.PHONY: run
run:
	@ALLEY_AI="$(AI)" nohup $(CURDIR)/alley "$(WS)" >/dev/null 2>&1 &
