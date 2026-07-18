# Convenience wrapper around the fleet scripts. Run `make` for the list.
.DEFAULT_GOAL := help
SHELL := /bin/bash

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
	  | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

bootstrap: ## Provision this host (Docker, Claude Code, uv, tuning)
	./bootstrap.sh

doctor: ## Preflight the host (hardware, tooling, tuning, credentials)
	./bin/fleet-doctor

credentials: ## Configure git auth for your hosts (GitHub + Bitbucket)
	./bin/fleet-credentials setup

clone: ## Clone/update every repo in config/repos.tsv
	./bin/fleet-clone

image: ## Build the native-Docker workspace image
	docker build -f Dockerfile.workspace -t fleet-workspace .

.PHONY: help bootstrap doctor credentials clone image
