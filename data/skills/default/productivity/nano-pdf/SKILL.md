---
name: nano-pdf
description: "Edit PDF text/typos/titles via nano-pdf CLI (NL prompts)."
version: 1.0.0
author: community
license: MIT
metadata:
  hermes:
    tags: [PDF, Documents, Editing, NLP, Productivity]
    homepage: https://pypi.org/project/nano-pdf/
---

# nano-pdf

Edit PDFs using natural-language instructions. Point it at a page and describe what to change.

## Prerequisites

```bash
# Install with uv (recommended — already available in Hermes)
uv pip install nano-pdf

# Or with pip
pip install nano-pdf
```

## Usage

```bash
nano-pdf edit <file.pdf> <page_number> "<instruction>"
```

## Examples

```bash
# Change a title on page 1
nano-pdf edit deck.pdf 1 "Change the title to 'Q3 Results' and fix the typo in the subtitle"

# Update a date on a specific page
nano-pdf edit report.pdf 3 "Update the date from January to February 2026"

# Fix content
nano-pdf edit contract.pdf 2 "Change the client name from 'Acme Corp' to 'Acme Industries'"
```

## Notes

- Page numbers may be 0-based or 1-based depending on version — if the edit hits the wrong page, retry with ±1
- Always verify the output PDF after editing (use `read_file` to check file size, or open it)
- The tool uses an LLM under the hood — requires an API key (check `nano-pdf --help` for config)
- Works well for text changes; complex layout modifications may need a different approach

## When nano-pdf Fails (No API Key / Image-Based PDFs)

If `nano-pdf` fails with `GEMINI_API_KEY not found` or the PDF is a screenshot/scan (image-based), use this Python-based fallback.

Two scenarios: **single-page** edit and **multi-page batch** edit (same text on every page).

### Prerequisites

```bash
# System deps
sudo apt-get install poppler-utils tesseract-ocr tesseract-ocr-chi-sim

# Python deps (use uv pip install --system if no venv)
uv pip install --system pdf2image pillow pytesseract pypdf
```

### Step 0: Locate the Text with OCR

Before editing, always run OCR to find the exact bounding box of the text to replace:

```python
from pdf2image import convert_from_path
import pytesseract

images = convert_from_path("input.pdf", first_page=1, last_page=1, dpi=200)
data = pytesseract.image_to_data(images[0], lang='chi_sim+eng',
                                  output_type=pytesseract.Output.DICT)

# Find target text and its coordinates
for i in range(len(data['text'])):
    t = data['text'][i].strip()
    if "your target text" in t:
        print(f"Found: x={data['left'][i]}, y={data['top'][i]}, "
              f"w={data['width'][i]}, h={data['height'][i]}")
```

Use `lang='chi_sim+eng'` for Chinese documents, `lang='eng'` for English-only.

### Method A: Single-Page Edit

```python
from PIL import Image, ImageDraw, ImageFont
from pdf2image import convert_from_path

images = convert_from_path("input.pdf")
img = images[page_index]  # 0-indexed
draw = ImageDraw.Draw(img)

# Cover old text with background color
draw.rectangle((x1, y1, x2, y2), fill=(255, 255, 255))

# Draw new text
font = ImageFont.truetype("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", size)
draw.text((x_pos, y_pos), "new text", fill=(31, 35, 41), font=font)

# Save back as PDF
img.save("output.pdf", "PDF", resolution=150)
```

### Method B: Multi-Page Batch Edit (Same Text on Every Page)

When the same text (e.g. a date footer, account number, or watermark) appears at the same position on every page:

```python
from PIL import Image, ImageDraw, ImageFont
from pdf2image import convert_from_path
from pypdf import PdfReader, PdfWriter
import io

# Convert ALL pages at once
pages = convert_from_path("input.pdf", dpi=200)
font = ImageFont.truetype("/path/to/font.ttf", font_size)

# Apply the same edit to every page
writer = PdfWriter()
for page_img in pages:
    draw = ImageDraw.Draw(page_img)
    draw.rectangle((x1, y1, x2, y2), fill=(255, 255, 255))
    draw.text((x_pos, y_pos), "new text", fill=(0, 0, 0), font=font)

    buf = io.BytesIO()
    page_img.save(buf, format='PDF', resolution=200)
    buf.seek(0)
    writer.add_page(PdfReader(buf).pages[0])

writer.write("output.pdf")
```

Tips:
- `dpi=200` is a good balance of quality vs memory. Higher DPI = sharper text but slower processing.
- If pages are very numerous (>50), process in batches or increase DPI only for the first/last pages you'll verify.
- Always verify output by OCR-checking a few pages (first, middle, last).

### Pitfalls

- **Font matching**: Email screenshots often use sans-serif fonts; `WenQuanYi Zen Hei` (文泉驿正黑) or `DejaVu Sans` work well. Adjust font size to match original — OCR-reported text height is a guide, not exact.
- **Text color**: Sample the original text pixels to get exact RGB (typically ~(31, 35, 41) for dark email text, not pure black (0,0,0)).
- **Centering new text**: If the new text is shorter, compute center-aligned position:
  ```python
  center_x = old_x + old_w // 2
  new_x = center_x - new_w // 2
  ```
- **Vertical baseline alignment**: When replacing text on the same line as other existing text (e.g. replacing an account number but keeping "AWS Account ID:"), align the new text's **vertical baseline** to match. Run a pixel-range test to find the font's internal offset:
  ```python
  # Render test text and measure actual pixel range
  test_img = Image.new('RGB', (500, 80), (255, 255, 255))
  d = ImageDraw.Draw(test_img)
  d.text((10, 10), "sample text", fill=(0, 0, 0), font=font)
  top_px, bottom_px = 999, 0
  for ty in range(80):
      for tx in range(500):
          if test_img.getpixel((tx, ty))[0] < 80:
              top_px = min(top_px, ty)
              bottom_px = max(bottom_px, ty)
  offset = top_px - 10  # offset from draw.y to first dark pixel
  draw_y = existing_text_top_y - offset
  ```
  This ensures the new text starts at the same y-position as adjacent existing text.
- **Font sizing by pixel height**: OCR-reported text height (e.g. h=68 at 300 DPI) includes padding. To match, find the font size that produces a rendered pixel height closest to the existing text:
  ```python
  for size in range(50, 100, 2):
      font = ImageFont.truetype(font_path, size)
      test_img = Image.new('RGB', (500, 80), (255, 255, 255))
      d = ImageDraw.Draw(test_img)
      d.text((10, 10), text, fill=(0, 0, 0), font=font)
      # Measure actual dark-pixel vertical range
      # ...
      if target - 3 <= h <= target + 3:
          break
  ```
- **Adjacent character preservation**: When covering old text with a white rectangle, make sure you don't also cover punctuation or adjacent characters (e.g. colon after "ID:"). Use pixel-level dark pixel analysis to find exact edges:
  ```python
  img_rgb = img.convert('RGB')
  rightmost = 0
  for y in range(top, bottom):
      for x in range(start, end):
          if sum(img_rgb.getpixel((x, y))) / 3 < 80:
              rightmost = max(rightmost, x)
  # Start white rectangle at rightmost + padding
  draw.rectangle((rightmost + 2, y1, x2, y2), fill=(255, 255, 255))
  ```
- **Multi-field edits on the same page**: If replacing multiple text elements on one page (e.g. account number AND date footer), do all edits on the same image before converting back to PDF — one `draw` object, multiple `rectangle`+`text` calls.
- **Pixel-level gap verification**: After editing, verify the spacing between existing and new text looks natural by checking for dark pixels in the gap:
  ```python
  gap_has_dark = False
  for y in range(top, bottom):
      for x in range(gap_start, gap_end):
          if sum(img_rgb.getpixel((x, y))) / 3 < 80:
              gap_has_dark = True  # text is too close or overlapping
  ```
  Natural word spacing is typically 15–30px depending on DPI and font size.
- **Verify with OCR**: After editing, OCR the modified image — if the text is wrong or missing, the white rectangle or font is misaligned. Tweak coordinates and re-run.
- **Output type**: The resulting PDF will be image-based (no selectable text), fine for screenshots/scans but not for text-searchable documents.
