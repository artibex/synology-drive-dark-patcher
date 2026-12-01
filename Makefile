# Synology Drive Dark Mode Patcher
#
#   make            == make help
#   make apply      Dark Mode installieren / nach einem App-Update erneuern
#   make verify     Beweis: sind noch helle Flächen übrig?
#   make status     Was ist installiert, was ist gepatcht?
#   make remove     Original wiederherstellen (Backups bleiben)
#   make uninstall  remove + State-Verzeichnis löschen
#   make test       Unit- und End-to-End-Tests (ohne echte App)
#   make docs       Technische Doku bauen (MkDocs -> site/)
#   make docs-serve Doku lokal mit Live-Reload ansehen
#   make docs-check Strikter Build (wie in der CI)
#
# Variablen:
#   APP=/pfad/SynologyDrive.app   abweichender Installationspfad
#   PYTHON=python3.12             anderer Interpreter
#   FLAGS="--dry-run"             Zusatzoptionen für den Patcher

APP       ?= $(HOME)/.SynologyDrive/SynologyDrive.app
PYTHON    ?= python3
PATCHER   := $(PYTHON) patcher.py
FLAGS     ?=
DOCS_PY   ?= $(PYTHON)
DOCS_VENV ?= .venv-docs
# nutzt die Projekt-venv, wenn vorhanden – sonst global installiertes mkdocs
MKDOCS    := $(if $(wildcard $(DOCS_VENV)/bin/mkdocs),$(DOCS_VENV)/bin/mkdocs,$(DOCS_PY) -m mkdocs)

.DEFAULT_GOAL := help
.PHONY: help apply patch verify status remove uninstall test dry-run docs docs-serve docs-check docs-deps clean

help: ## Diese Hilfe
	@printf '\033[1mSynology Drive Dark Mode Patcher\033[0m\n\n'
	@printf '  \033[36mmake apply\033[0m       Dark Mode anwenden (auch nach App-Update)\n'
	@printf '  \033[36mmake verify\033[0m      prüfen, ob noch helle Flächen übrig sind\n'
	@printf '  \033[36mmake status\033[0m      Zustand anzeigen\n'
	@printf '  \033[36mmake remove\033[0m      Original wiederherstellen (Backups bleiben)\n'
	@printf '  \033[36mmake uninstall\033[0m   remove + Backups/State löschen\n'
	@printf '  \033[36mmake test\033[0m        Tests ausführen\n'
	@printf '  \033[36mmake docs\033[0m        Doku bauen (site/)\n'
	@printf '  \033[36mmake docs-serve\033[0m  Doku mit Live-Reload auf :8000\n'
	@printf '  \033[36mmake dry-run\033[0m     nur zeigen, was apply tun würde\n\n'
	@printf '  APP=%s\n' "$(APP)"
	@printf '  Patcher-State: $$XDG_DATA_HOME/synology-drive-dark (Default ~/.local/share)\n'

apply: ## Dark Mode installieren / erneuern
	$(PATCHER) apply --app "$(APP)" $(FLAGS)

patch: apply ## Alias für apply (z. B. nach einem App-Update)

verify: ## Prüfen, ob helle Flächen übrig sind
	$(PATCHER) verify --app "$(APP)" $(FLAGS)

status: ## Installationszustand anzeigen
	$(PATCHER) status --app "$(APP)" $(FLAGS)

remove: ## Original-Dateien wiederherstellen
	$(PATCHER) remove --app "$(APP)" $(FLAGS)

uninstall: ## Original wiederherstellen und State löschen
	$(PATCHER) uninstall --app "$(APP)" $(FLAGS)

dry-run: ## Nur anzeigen, was apply ändern würde
	$(PATCHER) apply --app "$(APP)" --dry-run $(FLAGS)

test: ## Tests (unittest, keine App nötig)
	$(PYTHON) -m unittest discover -s tests -v

docs-deps: ## Doku-Abhängigkeiten in .venv-docs installieren (PEP 668-kompatibel)
	$(DOCS_PY) -m venv $(DOCS_VENV)
	$(DOCS_VENV)/bin/pip install -q --upgrade pip
	$(DOCS_VENV)/bin/pip install -q -r requirements-docs.txt
	@echo "→ $(DOCS_VENV)/bin/mkdocs wird ab jetzt von 'make docs' benutzt"

docs: ## Doku nach site/ bauen
	$(MKDOCS) build

docs-check: ## Strikter Build – bricht bei toten Links/Nav-Fehlern ab (wie CI)
	$(MKDOCS) build --strict

docs-serve: ## Doku mit Live-Reload servieren
	$(MKDOCS) serve -a 127.0.0.1:8000

clean: ## Bytecode/Test-Artefakte entfernen
	rm -rf __pycache__ tests/__pycache__ .pytest_cache site
