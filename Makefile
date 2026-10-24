# Coolita TV remote — deployment and development shortcuts.
# Run `make` (or `make help`) to list the targets.

SHELL := /bin/bash

COMPOSE   := docker compose
CONTAINER := coolita-tv-remote
PYTHON    ?= python3
VENV      := .venv

.DEFAULT_GOAL := help
.PHONY: help start stop restart status logs logs-follow build rebuild down clean shell \
        autostart setup dev dev-backend dev-frontend test lint

help: ## Show this help
	@awk 'BEGIN {FS = ":.*## "; printf "\nCoolita TV remote\n\nUsage: make <target>\n\n"} /^[a-zA-Z_-]+:.*## / {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)
	@echo

start: ## Start the app in the background (builds the image only if it is missing)
	$(COMPOSE) up -d
	@echo "UI: http://localhost:8100"

stop: ## Stop the app but keep the container (so the next start is instant)
	$(COMPOSE) stop

restart: ## Restart the running container without rebuilding
	$(COMPOSE) restart

status: ## Show container state, restart policy and Docker's boot setting
	@$(COMPOSE) ps
	@docker inspect --format 'restart policy: {{.HostConfig.RestartPolicy.Name}}' $(CONTAINER) 2>/dev/null \
		|| echo "restart policy: container not created yet (run 'make start')"
	@printf 'docker on boot: %s\n' "$$(systemctl is-enabled docker 2>/dev/null || echo unknown)"

logs: ## Show the last 200 log lines
	$(COMPOSE) logs --tail=200

logs-follow: ## Follow the container logs live
	$(COMPOSE) logs -f --tail=200

build: ## Build the image without starting it
	$(COMPOSE) build

rebuild: ## Rebuild the image and restart (run after frontend/backend edits)
	$(COMPOSE) up -d --build
	@echo "UI: http://localhost:8100"

down: ## Remove the container (it will no longer auto-start after a reboot)
	$(COMPOSE) down

clean: ## Remove the container and the locally built image
	$(COMPOSE) down --rmi local

shell: ## Open a shell inside the running container
	docker exec -it $(CONTAINER) /bin/sh

autostart: start ## Make the app start automatically after every reboot (needs sudo once)
	sudo systemctl enable --now docker
	@echo "Done. The container's restart policy keeps it running across reboots."
	@echo "Use 'make stop' (not 'make down') when you want it to stay stopped."

setup: ## Install backend and frontend dependencies for local development
	$(PYTHON) -m venv $(VENV)
	$(VENV)/bin/pip install -r requirements-dev.txt
	cd frontend && npm install

dev: dev-backend ## Run the backend from source with auto-reload on :8100

dev-backend: ## Run the backend from source with auto-reload
	mkdir -p backend/static/assets
	cd backend && ../$(VENV)/bin/uvicorn main:app --host 0.0.0.0 --port 8100 --reload

dev-frontend: ## Run the Vite dev server on :5173
	cd frontend && npm run dev

test: ## Run the unit tests
	$(VENV)/bin/pytest

lint: ## Lint with ruff
	$(VENV)/bin/ruff check .
