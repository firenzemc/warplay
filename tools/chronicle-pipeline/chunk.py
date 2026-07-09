"""Split the OCR text into ~40-page chunk files for extraction agents."""

import re
from pathlib import Path

SCRATCH = Path(__file__).parent
text = (SCRATCH / "dashiji_ocr.txt").read_text(encoding="utf-8")
pages = re.split(r"\n=== PAGE (\d+) ===\n", text)
# re.split yields ['', '1', page1text, '2', page2text, ...]
entries = list(zip(pages[1::2], pages[2::2]))
print(f"{len(entries)} pages parsed")

CHUNK = 40
for start in range(0, len(entries), CHUNK):
    part = entries[start : start + CHUNK]
    n = start // CHUNK + 1
    out = SCRATCH / f"chunk_{n:02d}_p{part[0][0]}-p{part[-1][0]}.txt"
    out.write_text(
        "".join(f"\n=== PAGE {num} ===\n{body}" for num, body in part),
        encoding="utf-8",
    )
    print(out.name, sum(len(b) for _, b in part), "chars")
