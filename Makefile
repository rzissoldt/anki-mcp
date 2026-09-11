IMAGE ?= sprachapp-mcp:local
COMPOSE ?= docker compose
SERVICE ?= sprachapp

.DEFAULT_GOAL := help

.PHONY: help build rebuild up mcp shell sync status decks stats db-upgrade logs clean prune

help: ## Show available targets
	@awk 'BEGIN {FS = ":.*##"; printf "SprachApp MCP — make targets\n\n"} \
		/^[a-zA-Z0-9_.-]+:.*?##/ { printf "  %-14s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

build: ## Build image (downloads SUBTLEX/HowNet/HSK and seeds SQLite)
	$(COMPOSE) build $(SERVICE)

rebuild: ## Rebuild image without cache
	$(COMPOSE) build --no-cache $(SERVICE)

up: mcp ## Alias for mcp (stdio server)

mcp: ## Run MCP stdio server (use with Cursor docker MCP config)
	$(COMPOSE) run --rm -i $(SERVICE) sprachapp-mcp

shell: ## Interactive shell inside a one-off container
	$(COMPOSE) run --rm -it --entrypoint /bin/sh $(SERVICE)

sync: ## Sync Anki notes via AnkiConnect on the host
	$(COMPOSE) run --rm $(SERVICE) sprachapp anki sync

status: ## Check AnkiConnect connectivity from the container
	$(COMPOSE) run --rm $(SERVICE) sprachapp anki status

decks: ## List Anki decks
	$(COMPOSE) run --rm $(SERVICE) sprachapp anki decks

stats: ## Show local DB stats
	$(COMPOSE) run --rm $(SERVICE) sprachapp db stats

db-upgrade: ## Apply Alembic migrations on the volume DB
	$(COMPOSE) run --rm $(SERVICE) sprachapp db upgrade

logs: ## Follow compose logs (if a detached service is running)
	$(COMPOSE) logs -f $(SERVICE)

clean: ## Remove compose containers for this project
	$(COMPOSE) down --remove-orphans

prune: ## Remove containers and the persistent SQLite volume (destructive)
	$(COMPOSE) down --remove-orphans -v
