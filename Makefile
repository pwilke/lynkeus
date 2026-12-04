# Build the example PDFs and check lynkeus's verdict on each pair.
#
#   make            build every example PDF
#   make test       build, then run every check in examples/tests.tsv
#   make -j8 test   same, in parallel
#   make retest     run the checks again even if nothing changed
#   make clean      remove build/
#
# Requires uv, pdflatex (with beamer), typst, qpdf, ImageMagick, poppler-utils.
# The Typst examples use the public @preview/polylux package (downloaded on
# first use) and only Typst's built-in fonts.

SHELL   := /bin/bash
PYTHON  ?= python3
TYPST   ?= typst
PDFLATEX ?= pdflatex
# how the checks run lynkeus: from this checkout, through uv
LYNKEUS ?= uv run --quiet --project $(CURDIR) lynkeus
export LYNKEUS

B  := build
EX := examples

# Fixed timestamps make the builds reproducible; "meta" uses a second one so
# that it differs from "base" only in its metadata.
EPOCH      := 1767225600
EPOCH_META := 1767312000

VARIANTS := base meta text addpage rmpage addimg chgimg
DOCS     := latex-article latex-beamer typst-document typst-slides
ASSETS   := $(addprefix $(EX)/assets/,figure-a.png figure-b.png figure-c.png signature.png)
DOC_PDFS := $(foreach d,$(DOCS),$(foreach v,$(VARIANTS),$(B)/$(d)/$(v).pdf))
STAMP_PDFS := $(B)/stamp/signed.pdf $(B)/stamp/filled.pdf
PDFS     := $(DOC_PDFS) $(STAMP_PDFS)

HASH  := \#
TESTS := $(shell awk -F'\t' '!/^$(HASH)/ && NF {print $$1}' $(EX)/tests.tsv)

# variant name -> value passed to the document, and its timestamp
src_variant = $(if $(filter meta,$(1)),base,$(1))
epoch       = $(if $(filter meta,$(1)),$(EPOCH_META),$(EPOCH))

.PHONY: all test retest clean assets sync
.DELETE_ON_ERROR:

all: $(PDFS)
assets: $(ASSETS)

# ---------------------------------------------------------------- images
# Drawn with ImageMagick; -strip and no date chunks keep them reproducible.
IM_OUT := -strip -define png:exclude-chunks=date,time
# figure-b differs from figure-a in its third bar: taller and orange
BAR3_figure-a := -draw 'rectangle 330,180 410,320'
BAR3_figure-b := -fill '\#e07b39' -draw 'rectangle 330,60 410,320'

$(EX)/assets/figure-a.png $(EX)/assets/figure-b.png: | $(EX)/assets
	magick -size 600x360 xc:white -fill none -stroke '#333333' -strokewidth 3 \
	  -draw 'line 50,320 570,320' -draw 'line 50,320 50,30' -stroke none \
	  -fill '#3b6fb6' -draw 'rectangle 90,200 170,320' -draw 'rectangle 210,140 290,320' \
	  $(BAR3_$(basename $(@F))) \
	  -fill '#3b6fb6' -draw 'rectangle 450,110 530,320' $(IM_OUT) $@

$(EX)/assets/figure-c.png: | $(EX)/assets
	magick -size 400x400 xc:white -stroke white -strokewidth 4 \
	  -fill '#3b6fb6' -draw 'circle 200,200 200,40' \
	  -fill '#e07b39' -draw 'path "M 200,200 L 200,40 A 160,160 0 0,1 352,250 Z"' $(IM_OUT) $@

$(EX)/assets/signature.png: | $(EX)/assets
	magick -size 340x120 xc:none -fill none -stroke '#1a2b6d' -strokewidth 4 \
	  -draw 'path "M 15,85 C 40,10 75,10 80,60 S 105,110 125,55 C 140,15 160,95 185,60 Q 205,30 225,70 T 270,55 L 325,40"' \
	  -draw 'path "M 60,100 Q 160,80 300,95"' $(IM_OUT) $@

$(EX)/assets:
	mkdir -p $@

# ---------------------------------------------------------------- LaTeX
# pdflatex runs twice so that beamer's frame totals are right.
define latex_rule
$(B)/latex-$(1)/%.pdf: $(EX)/latex-$(1)/$(2) $(ASSETS)
	@mkdir -p $$(@D)
	cd $(EX)/latex-$(1) && for i in 1 2; do \
	  SOURCE_DATE_EPOCH=$$(call epoch,$$*) FORCE_SOURCE_DATE=1 \
	  $(PDFLATEX) -interaction=nonstopmode -halt-on-error \
	    -output-directory=$$(abspath $$(@D)) -jobname=$$* \
	    "\def\variant{$$(call src_variant,$$*)}\input{$(2)}" > /dev/null \
	  || { tail -20 $$(abspath $$(@D))/$$*.log; exit 1; }; done
endef
$(eval $(call latex_rule,article,article.tex))
$(eval $(call latex_rule,beamer,slides.tex))

# ---------------------------------------------------------------- Typst
define typst_rule
$(B)/typst-$(1)/%.pdf: $(EX)/typst-$(1)/$(2) $(ASSETS)
	@mkdir -p $$(@D)
	$(TYPST) compile --root $(EX) --ignore-system-fonts --creation-timestamp $$(call epoch,$$*) \
	  --input variant=$$(call src_variant,$$*) $$< $$@
endef
$(eval $(call typst_rule,document,document.typ))
$(eval $(call typst_rule,slides,slides.typ))

# ---------------------------------------------------------------- stamp
# Paste an image (and some text) onto an existing PDF, the way a
# fill-and-sign tool would: build a transparent overlay page, then let
# qpdf lay it over the target pages.
STAMP_TARGET := $(B)/latex-article/base.pdf

$(B)/stamp/%-overlay.pdf: $(EX)/stamp/%-overlay.typ $(EX)/stamp/common.typ $(ASSETS)
	@mkdir -p $(@D)
	$(TYPST) compile --root $(EX) --ignore-system-fonts --creation-timestamp $(EPOCH) $< $@

# signature on the last page
$(B)/stamp/signed.pdf: $(STAMP_TARGET) $(B)/stamp/signature-overlay.pdf
	qpdf $< --overlay $(word 2,$^) --from=1 --to=z -- $@

# name, date and tick box on page 1, signature on the last page
$(B)/stamp/filled.pdf: $(STAMP_TARGET) $(B)/stamp/form-overlay.pdf
	qpdf $< --overlay $(word 2,$^) --from=1-2 --to=1,z -- $@

# ---------------------------------------------------------------- tests
# One check per line of examples/tests.tsv; see examples/check.sh. Each check
# records pass/fail in build/tests/NAME.status instead of stopping make, so
# that every check runs and build/reports/index.html is always written; the
# test target then fails if any check failed.
STATUS := $(TESTS:%=$(B)/tests/%.status)

test: $(STATUS)
	@$(PYTHON) $(EX)/report-index.py $(EX)/tests.tsv $(B)
	@failed=$$(grep -lx fail $(STATUS) | xargs -r -n1 basename | sed 's/\.status$$//'); \
	echo "report index: $(B)/reports/index.html"; \
	if [ -n "$$failed" ]; then \
	  echo "$$(echo $$failed | wc -w) of $(words $(TESTS)) checks failed:" $$failed; exit 1; \
	fi; \
	echo "all $(words $(TESTS)) checks passed"

# create or update .venv once, before the checks run in parallel
sync:
	@uv sync --quiet

$(B)/tests/%.status: $(PDFS) $(wildcard src/lynkeus/*.py) pyproject.toml \
                     $(EX)/tests.tsv $(EX)/check.sh | sync
	@mkdir -p $(@D)
	@if $(EX)/check.sh $* $(EX)/tests.tsv $(B) > $(B)/tests/$*.log; \
	then echo pass > $@; else echo fail > $@; fi; cat $(B)/tests/$*.log

retest:
	rm -rf $(B)/tests $(B)/reports
	$(MAKE) test

clean:
	rm -rf $(B)
