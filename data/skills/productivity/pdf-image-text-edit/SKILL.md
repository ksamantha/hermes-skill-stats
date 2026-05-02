---
name: pdf-image-text-edit
description: Replace text in PDFs via image conversion — convert to images, OCR to find positions, PIL to overlay replacement text, reassemble into PDF. Fallback when nano-pdf isn't available (no API key) or for screenshot-based PDFs.
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [PDF, Editing, Image-Processing, OCR, PIL]
    related_skills: [nano-pdf, ocr-and-documents]
---

# Image-Based PDF Text Editing

Fallback approach when `nano-pdf` is unavailable (no API key, offline) or the PDF is screenshot/image-based with no selectable text layer.

## When to use

- `nano-pdf` fails with "GEMINI_API_KEY not found" or similar API/dependency errors
- PDF is a screenshot, scan, or image-based (pypdf extract_text() returns empty)
- Need to batch-replace the same text across many pages (e.g., dates, account IDs in footers)
- Need fine-grained pixel-level control over text positioning

Do NOT use for text-based PDFs where the text layer is intact — try `nano-pdf` first, or use `pymupdf` for text edits.

## Prerequisites

```bash
pip install pdf2image pillow pytesseract pypdf
sudo apt-get install poppler-utils tesseract-ocr tesseract-ocr-chi-sim  # for Chinese text
```

## Core workflow

### 1. Analyze the PDF

```python
from pdf2image import convert_from_path
import pytesseract

# Convert at 200 DPI (good balance of quality and speed)
pages = convert_from_path("file.pdf", dpi=200)
print(f"Total pages: {len(pages)}")

# OCR to find text positions
data = pytesseract.image_to_data(pages[0], lang='eng',
    output_type=pytesseract.Output.DICT)
for i in range(len(data['text'])):
    t = data['text'][i].strip()
    if target_text in t:
        print(f"Found at: x={data['left'][i]}, y={data['top'][i]}, "
              f"w={data['width'][i]}, h={data['height'][i]}")
```

### 2. Check surrounding content (CRITICAL — avoid the colon trap!)

Before covering any area, verify adjacent characters (colons, hyphens, punctuation) won't be erased:

```python
img_rgb = page.convert('RGB')
nearby = []
for y in range(top-5, top+h+5):
    for x in range(left-25, left+5):  # check 25px before the target
        p = img_rgb.getpixel((x, y))
        if sum(p)/3 < 80:
            nearby.append((x, y))
if nearby:
    print(f"DANGER: {len(nearby)} nearby dark pixels — adjust cover area!")
    # Rightmost nearby pixel tells you where cover must START
    cover_start = max(x for x, y in nearby) + 2  # leave 2px buffer
else:
    cover_start = left - pad
```

### 3. Measure font rendering

PIL's `textbbox()` doesn't reflect actual rendered pixel bounds. Always test render:

```python
from PIL import Image, ImageDraw, ImageFont
font_path = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'

def measure_font(text, font_size, draw_y=5):
    """Returns (top_offset, bottom_offset, rendered_h, rendered_w)."""
    font = ImageFont.truetype(font_path, font_size)
    test = Image.new('RGB', (500, 80), (255, 255, 255))
    d = ImageDraw.Draw(test)
    d.text((10, draw_y), text, fill=(0, 0, 0), font=font)

    min_y, max_y, min_x, max_x = 999, 0, 999, 0
    for ty in range(80):
        for tx in range(500):
            if test.getpixel((tx, ty))[0] < 80:
                min_y = min(min_y, ty)
                max_y = max(max_y, ty)
                min_x = min(min_x, tx)
                max_x = max(max_x, tx)
    return {
        'top_offset': min_y - draw_y,   # add to draw_y to get pixel top
        'bottom_offset': max_y - draw_y, # add to draw_y to get pixel bottom
        'h': max_y - min_y,
        'w': max_x - min_x,
        'left_offset': min_x - 10        # add to draw_x to get pixel left
    }
```

### 4. Cover old text and write new text

```python
draw = ImageDraw.Draw(page)
font = ImageFont.truetype(font_path, font_size)
m = measure_font(new_text, font_size)

# Cover with white (FIXME: adjust bounds to avoid nearby chars)
pad = 3
draw.rectangle((left-pad, top-pad, left+w+pad, top+h+pad),
               fill=(255, 255, 255))

# Draw new text, aligning vertically with surrounding text
draw_x = left - m['left_offset']
draw_y = top - m['top_offset']
draw.text((draw_x, draw_y), new_text, fill=(0, 0, 0), font=font)
```

### 5. Reassemble into PDF

```python
from pypdf import PdfReader, PdfWriter
import io

writer = PdfWriter()
for page_img in pages:
    buf = io.BytesIO()
    page_img.save(buf, format='PDF', resolution=200)
    buf.seek(0)
    writer.add_page(PdfReader(buf).pages[0])
writer.write("output.pdf")
```

## Pitfalls

- **Colon erasure (最常犯的错误)**: When replacing text after "ID:", covering 3px past the OCR box erases the colon. Always pixel-scan the area **before** covering.
- **Font mismatch**: DejaVu Sans may differ from the PDF's font. Always test-render and check actual pixel bounds, not getbbox().
- **Vertical alignment**: Match the **baseline** (bottom of rendered pixels), not just the top. Check surrounding text's bottom pixel y.
- **OCR box ≠ pixel box**: OCR bounding boxes include anti-aliasing padding. Verify with dark-pixel scan.
- **DPI consistency**: Use the same DPI for all steps (200 is recommended — 300 is overkill for most cases).
- **Color of text/background**: Most reports use black text on white background. For colored backgrounds, sample nearby pixels.
- **Same-width assumption**: Don't assume old and new text have the same pixel width. Always center the new text in the old text's bounding box.
- **Nano-pdf already installed**: Check `which nano-pdf` first — it may work for text-based PDFs without image conversion.

## Verification

```python
# Re-OCR the modified page to verify
import pytesseract
data = pytesseract.image_to_data(result_img, lang='eng',
    output_type=pytesseract.Output.DICT)

# Check that ALL parts of the target line exist and share the same y
line_items = [(data['text'][i], data['left'][i], data['top'][i])
    for i in range(len(data['text']))
    if data['text'][i].strip()]
for text, x, y in line_items:
    if y == expected_y:
        print(f"  '{text}' at x={x} y={y}")
```

## Real example: Batch date replacement across 76 pages

```python
pages = convert_from_path("report.pdf", dpi=200)
writer = PdfWriter()
font = ImageFont.truetype(font_path, 26)

for i, page in enumerate(pages):
    draw = ImageDraw.Draw(page)
    # Cover "3/23/2026" at known position
    draw.rectangle((136, 2068, 275, 2101), fill=(255, 255, 255))
    # Write "4/22/2025"
    draw.text((136, 2068), "4/22/2025", fill=(0, 0, 0), font=font)
    buf = io.BytesIO()
    page.save(buf, format='PDF', resolution=200)
    buf.seek(0)
    writer.add_page(PdfReader(buf).pages[0])

writer.write("output.pdf")
```
