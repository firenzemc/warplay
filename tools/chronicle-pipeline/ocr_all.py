"""OCR the whole 大事记 PDF with macOS Vision, one text file per page range."""

import sys
import fitz
from ocrmac import ocrmac

PDF = str(__import__("pathlib").Path(__file__).resolve().parents[2] / "reference" / "0827100.pdf")
OUT = "/private/tmp/claude-501/-Users-devmac-code-warplay/fd72aafd-1eba-4b25-aecc-749d6a1f0e03/scratchpad/dashiji_ocr.txt"

doc = fitz.open(PDF)
with open(OUT, "w", encoding="utf-8") as f:
    for i, page in enumerate(doc):
        pix = page.get_pixmap(dpi=200)
        png = f"/tmp/warplay_ocr_page.png"
        pix.save(png)
        try:
            res = ocrmac.OCR(png, language_preference=["zh-Hans"], recognition_level="accurate").recognize()
            text = "\n".join(r[0] for r in res)
        except Exception as e:
            text = f"[OCR ERROR: {e}]"
        f.write(f"\n=== PAGE {i + 1} ===\n{text}\n")
        if (i + 1) % 20 == 0:
            print(f"{i + 1}/{len(doc)}", flush=True)
print("DONE", flush=True)
