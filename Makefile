.PHONY: install uninstall test list

BIN_DIR := $(HOME)/bin

# Top-level docs that get symlinked into ~/.claude/, where CLAUDE.md can point at them.
DOCS := GO.md FAUX-PAS.md

# Skills and agents load as the caseydavenport plugin through CLAUDE_CODE_PLUGIN_DIRS in
# ~/.claude/settings.json. install links only what a plugin can't carry.
install:
	@for doc in $(DOCS); do \
		ln -sf $(CURDIR)/$$doc $(HOME)/.claude/$$doc; \
		echo "  link $$doc"; \
	done
	@mkdir -p $(BIN_DIR)
	@for script in $(wildcard $(CURDIR)/bin/*); do \
		name=$$(basename $$script); \
		ln -sf $$script $(BIN_DIR)/$$name; \
		echo "  link bin $$name"; \
	done
	@jq -e --arg dir "$(CURDIR)" '.env.CLAUDE_CODE_PLUGIN_DIRS // "" | split(":") | map(sub("^~"; env.HOME)) | index($$dir)' \
		$(HOME)/.claude/settings.json >/dev/null 2>&1 || \
		echo "  WARN add $(CURDIR) to env.CLAUDE_CODE_PLUGIN_DIRS in ~/.claude/settings.json to load the caseydavenport plugin"

# Remove symlinks that point into this repo.
uninstall:
	@for doc in $(DOCS); do \
		if [ -L "$(HOME)/.claude/$$doc" ] && [ "$$(readlink $(HOME)/.claude/$$doc)" = "$(CURDIR)/$$doc" ]; then \
			rm $(HOME)/.claude/$$doc; \
			echo "  unlink $$doc"; \
		fi; \
	done
	@for script in $(wildcard $(CURDIR)/bin/*); do \
		name=$$(basename $$script); \
		if [ -L "$(BIN_DIR)/$$name" ] && [ "$$(readlink $(BIN_DIR)/$$name)" = "$$script" ]; then \
			rm $(BIN_DIR)/$$name; \
			echo "  unlink bin $$name"; \
		fi; \
	done

# Run the self-tests of the linters the skills ship.
test:
	go -C standards-review/gostd test ./...
	uv run -q --python 3.12 pr/scripts/pr_lint.py --self-test
	python3 casey-voice/scripts/casey_lint.py --self-test
	python3 pr/scripts/arch_gate.py --self-test
	python3 pr/scripts/review_history.py --self-test
	python3 pr/scripts/review_edits.py --self-test
	python3 pr/scripts/pr_status.py --self-test

# Show each skill folder and whether .claude-plugin/plugin.json lists it.
list:
	@for skill in $(wildcard $(CURDIR)/*/SKILL.md); do \
		name=$$(basename $$(dirname $$skill)); \
		if jq -e --arg p "./$$name" '.skills | index($$p)' $(CURDIR)/.claude-plugin/plugin.json >/dev/null; then \
			echo "  ok   caseydavenport:$$name"; \
		else \
			echo "  miss $$name (add ./$$name to skills in .claude-plugin/plugin.json)"; \
		fi; \
	done
