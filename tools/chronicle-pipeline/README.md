# Chronicle → Scenario pipeline

The workflow that produced `data/scenarios/dongbei-1945.json` from a scanned
chronicle (《东北解放战争大事记》, 317 pages, no text layer). Reusable as a
template for turning any 大事记-style source into a warplay scenario:

1. **`ocr_all.py`** — rasterize each PDF page (PyMuPDF) and OCR it locally
   with macOS Vision (`ocrmac`, zh-Hans). Zero API cost, ~1s/page.
2. **`chunk.py`** — split the OCR text into ~40-page chunks.
3. **Extraction agents** — one LLM agent per chunk pulls structured records:
   `{d, unit, side, action, place, note}` for every corps/column-level
   movement, plus named battles and order-of-battle notes. Agents fix OCR
   typos from context and skip anything illegible.
4. **`geocode.py`** — geocode all place names via Nominatim (NE-China
   bounding box, 1 req/s, cached in `places.json`). Compound or historical
   names that fail get hand-filled in `manual_places.json`.
5. **`assemble.py`** — the only hand-curated part is its roster: unit
   metadata and a lineage mapping that folds 230 name variants
   (前身部队、改称、多单位枚举) into ~33 stable units. Everything else is
   mechanical: records → deduped day-keyed keyframes, battles → deduped
   events, diagnostics for every dropped record in `assemble_report.txt`.
6. Validate with the repo test suite (`pytest`), review diagnostics,
   adjust mapping, re-run — the pipeline is idempotent.

Paths in these scripts point at the scratchpad of the session that ran them;
adjust for reuse. Source PDFs stay in `reference/` (git-ignored — copyrighted
material is never committed; the extracted facts in the scenario file are not
copyrightable, and the source is cited in `sources`).
