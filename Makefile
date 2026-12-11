PYTHON ?= python3
QUARTO ?= quarto
SNAPSHOT ?= 2026-12-10

.PHONY: paper paper-check test-paper
paper:
	$(PYTHON) scripts/render_paper.py --snapshot "$(SNAPSHOT)" --quarto "$(QUARTO)"

paper-check:
	$(PYTHON) scripts/render_paper.py --snapshot "$(SNAPSHOT)" --verify-only

test-paper:
	$(PYTHON) -m unittest discover -s tests -p 'test_paper.py'
