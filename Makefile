PYTHON ?= python3
QUARTO ?= quarto
SNAPSHOT ?= 2026-12-10
MANIFEST_SHA256 ?=

.PHONY: paper paper-check test-paper
paper:
	$(PYTHON) scripts/render_paper.py --snapshot "$(SNAPSHOT)" --quarto "$(QUARTO)" $(if $(MANIFEST_SHA256),--manifest-sha256 "$(MANIFEST_SHA256)")

paper-check:
	$(PYTHON) scripts/render_paper.py --snapshot "$(SNAPSHOT)" --verify-only $(if $(MANIFEST_SHA256),--manifest-sha256 "$(MANIFEST_SHA256)")

test-paper:
	$(PYTHON) -m unittest discover -s tests -p 'test_paper.py'

BASE ?= 2026-12-10
BASE_SHA256 ?=
THROUGH ?=

.PHONY: refresh test-refresh
refresh:
	$(PYTHON) scripts/refresh_snapshot.py --base "$(BASE)" --through "$(THROUGH)" $(if $(BASE_SHA256),--base-manifest-sha256 "$(BASE_SHA256)")

test-refresh:
	$(PYTHON) -m unittest discover -s tests -p 'test_refresh.py'
