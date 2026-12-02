"""Generate print-ready legal contact sheets."""
import argparse
import hashlib
import io
import json
import subprocess
import math
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime
from sources import inputs
from pathlib import Path

from PIL import Image, ImageOps
from reportlab.lib.pagesizes import A4, LEGAL, LETTER
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

PAPER = {"legal": LEGAL, "letter": LETTER, "a4": A4}
SETTINGS = Path.home() / "Library/Application Support/Screenshot Sheets/settings.json"
DEFAULTS = {
    "layout": "grid", "paper_size": "legal", "orientation": "auto",
    "margins_inches": None, "header": "", "footer": "",
    "rows": 4, "columns": 4, "pages_per_pdf": 20,
}
DATE_PATTERN = re.compile(r"(?<!\d)((?:19|20)\d{2})[-:](\d{2})[-:](\d{2})(?!\d)(?:[ T_]+(?:at\s+)?(\d{1,2})[:.\-](\d{2})(?:[:.\-](\d{2}))?\s*(AM|PM)?)?", re.I)


class PrintLayout:
    def __init__(self, options):
        preset = options["layout"]
        if preset not in ("grid", "landscape"):
            raise ValueError("Layout must be grid or landscape.")
        self.grid = preset == "grid"
        paper = options["paper_size"]
        if paper not in PAPER:
            raise ValueError("Paper size must be legal, letter, or a4.")
        orientation = options["orientation"]
        if orientation not in ("auto", "portrait", "landscape"):
            raise ValueError("Orientation must be auto, portrait, or landscape.")
        self.width, self.height = PAPER[paper]
        if orientation == "landscape" or (orientation == "auto" and not self.grid):
            self.width, self.height = self.height, self.width
        margins = options["margins_inches"]
        if margins is None:
            margins = [0.25 if self.grid else 0.5] * 4
        if not isinstance(margins, list) or len(margins) != 4 or any(
            type(n) not in (int, float) or not math.isfinite(n) or n < 0 for n in margins
        ):
            raise ValueError("Margins must be four nonnegative numbers in top, right, bottom, left order.")
        top, right, bottom, self.left = [n * 72 for n in margins]
        self.right = self.width - right
        self.header = options["header"]
        self.footer = options["footer"]
        for label in ("header", "footer"):
            if not isinstance(options[label], str) or len(options[label].splitlines()) > 1:
                raise ValueError(f"{label.title()} must be a single line of text.")
        for key in ("rows", "columns", "pages_per_pdf"):
            value = options[key]
            if type(value) is not int or value < 1:
                raise ValueError(f"{key} must be a positive integer.")
        self.rows = options["rows"] if self.grid else 2
        self.columns = options["columns"] if self.grid else 7
        self.limit = options["pages_per_pdf"]
        self.top = top + (17 if self.header else 0)
        self.bottom = bottom
        self.gap = 4 if self.grid else 5
        footer_space = 28 if self.footer else 16
        self.cell_w = (self.right - self.left - (self.columns - 1) * self.gap) / self.columns
        self.cell_h = (self.height - self.top - bottom - footer_space - (self.rows - 1) * self.gap) / self.rows
        if self.cell_w < 44 or self.cell_h < 34:
            raise ValueError("The selected paper, margins, and grid leave too little space for screenshots.")


def read_settings(path):
    if not path.exists():
        return DEFAULTS.copy()
    values = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(values, dict) or values.keys() - DEFAULTS.keys():
        raise ValueError("Settings must be a JSON object using the documented setting names.")
    return DEFAULTS | values


def edit_settings():
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    try:
        with SETTINGS.open("x", encoding="utf-8") as file:
            json.dump(DEFAULTS, file, indent=2)
            file.write("\n")
    except FileExistsError:
        pass
    subprocess.run(["/usr/bin/open", "-e", str(SETTINGS)], check=True)


def fit_text(text, width, size):
    if stringWidth(text, "Helvetica", size) <= width:
        return text
    while text and stringWidth(text + "…", "Helvetica", size) > width:
        text = text[:-1]
    return text + "…" if text else ""


def page_labels(pdf, spec, filename, number, total):
    pdf.setFillGray(.25)
    pdf.setFont("Helvetica", 8)
    width = spec.right - spec.left
    if spec.header:
        pdf.drawString(spec.left, spec.height - spec.top + 6, fit_text(spec.header, width, 8))
    if spec.footer:
        pdf.drawString(spec.left, spec.bottom + 16, fit_text(spec.footer, width, 8))
    count = f"{number} of {total}"
    pdf.drawRightString(spec.right, spec.bottom + 4, count)
    pdf.drawString(spec.left, spec.bottom + 4,
                   fit_text(filename, width - stringWidth(count, "Helvetica", 8) - 10, 8))


def default_destination():
    drive = Path.home() / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
    if not drive.is_dir():
        raise ValueError("iCloud Drive is unavailable. Enable it in System Settings to save to iCloud Drive → Screenshot Sheets.")
    return drive / "Screenshot Sheets"


@dataclass
class Item:
    path: Path
    when: datetime | None
    has_time: bool
    ratio: float
    digest: str
    name: str


def parse_date(value):
    if isinstance(value, bytes):
        value = value.decode("ascii", errors="ignore")
    match = DATE_PATTERN.search(str(value))
    if not match:
        return None, False
    year, month, day, hour, minute, second, meridiem = match.groups()
    h = int(hour or 0)
    if meridiem:
        if not 1 <= h <= 12:
            return None, False
        h = h % 12 + 12 * (meridiem.upper() == "PM")
    try:
        return datetime(int(year), int(month), int(day), h, int(minute or 0), int(second or 0)), hour is not None
    except ValueError:
        return None, False


def date_for(im, path, photos_date):
    exif = im.getexif()
    camera = exif.get_ifd(0x8769)
    if isinstance(photos_date, datetime):
        return photos_date, True
    for raw in (photos_date, camera.get(36867), exif.get(36867), im.info.get("Creation Time"), path.stem):
        when, has_time = parse_date(raw)
        if when:
            return when, has_time
    return None, False


def collect(paths, temp, photos_batch, keep_duplicates):
    found = {}
    duplicates = 0
    skipped_photos = []
    for path, original_name, date in inputs(paths, temp, photos_batch, skipped_photos):
        with path.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        with Image.open(path) as im:
            width, height = im.size
            if im.getexif().get(274) in (5, 6, 7, 8):
                width, height = height, width
            when, full = date_for(im, Path(original_name), date)
        item = Item(path, when, full, width / height, digest, original_name)
        key = (digest, len(found)) if keep_duplicates else digest
        if key in found:
            duplicates += 1
            if found[key].when is not None or when is None:
                continue
        found[key] = item
    if not found:
        if skipped_photos:
            raise ValueError("Photos returned no usable images. Try exporting the originals in Photos and dropping the files onto Screenshot Sheets.")
        raise ValueError("No supported screenshots were found in this batch.")
    items = sorted(found.values(), key=lambda i: (i.when or datetime.max, i.name.casefold(), i.digest))
    return items, duplicates, len(skipped_photos)


def layout(batch, spec):
    """Return (item, left, top, box width, box height) placements or None if full."""
    placements = []
    row = col = pos = 0
    while pos < len(batch):
        item = batch[pos]
        wide = item.ratio > 1
        span = 3 if wide else 1
        if col + span > spec.columns:
            row, col = row + 1, 0
        if row >= spec.rows:
            return None
        left = spec.left + col * (spec.cell_w + spec.gap)
        top = spec.top + row * (spec.cell_h + spec.gap)
        width = spec.cell_w * span + spec.gap * (span - 1)
        height = spec.cell_h - 13
        if wide and pos + 1 < len(batch) and batch[pos + 1].ratio > 1:
            following = batch[pos + 1]
            need1, need2 = width / item.ratio, width / following.ratio
            # Each caption has 15 pt. Give spare height to the taller image.
            space = spec.cell_h - 30
            available = min(space * .62, max(space / 2, space - need2))
            used = min(need1, available)
            placements.append((item, left, top, width, used))
            pos += 1
            top += used + 15
            item, height = following, space - used
        placements.append((item, left, top, width, height))
        pos += 1
        col += span
    return placements


def paginate(items, spec):
    # Precompute the longest feasible page and minimum number of pages per suffix.
    count = len(items)
    longest, needed = [0] * count, [0] * (count + 1)
    for start in reversed(range(count)):
        for size in range(1, min(14, count - start) + 1):
            if layout(items[start:start + size], spec) is None:
                break
            longest[start] = size
        needed[start] = 1 + min(needed[start + n] for n in range(1, longest[start] + 1))
    pages = []
    pos = 0
    while pos < count:
        target = math.ceil((count - pos) / needed[pos])
        feasible = [n for n in range(1, longest[pos] + 1) if needed[pos+n] == needed[pos]-1]
        n = min(feasible, key=lambda length: (abs(length-target), -length))
        pages.append(layout(items[pos:pos+n], spec))
        pos += n
    return pages


def caption(item):
    if not item.when:
        return "Capture date unknown"
    d = item.when
    text = f"{d:%b} {d.day}, {d.year}"
    if item.has_time:
        text += f"  {d.hour % 12 or 12}:{d:%M} {d:%p}"
    return text


def draw(canvas, placement, index, spec):
    item, left, top, box_w, box_h = placement
    w = min(box_w, box_h * item.ratio)
    h = w / item.ratio
    with Image.open(item.path) as src:
        im = ImageOps.exif_transpose(src)
        im.thumbnail((math.ceil(w * 5), math.ceil(h * 5)), Image.Resampling.LANCZOS)
        rgba = im.convert("RGBA")
        rgb = Image.new("RGB", rgba.size, "white")
        rgb.paste(rgba, mask=rgba.getchannel("A"))
        data = io.BytesIO()
        rgb.save(data, format="JPEG", quality=94, subsampling=0)
    data.seek(0)
    y = spec.height - top - h
    canvas.drawImage(ImageReader(data), left + (box_w-w)/2, y, w, h)
    canvas.setFillGray(0)
    canvas.setFont("Helvetica", 7.5)
    canvas.drawString(left, y-9, fit_text(caption(item), box_w - 24, 7.5))
    canvas.setFillGray(0.35)
    canvas.setFont("Helvetica", 7)
    canvas.drawRightString(left+box_w, y-9, f"{index:03}")


def draw_grid(pdf, item, slot, serial, spec):
    w, h = spec.cell_w, spec.cell_h
    row, col = divmod(slot, spec.columns)
    x = spec.left + col * (w + spec.gap)
    y = spec.height - spec.top - (row + 1) * h - row * spec.gap
    pad, foot = 1.5, 11
    iw = min(w - 2 * pad, (h - foot - 2 * pad) * item.ratio)
    ih = iw / item.ratio
    with Image.open(item.path) as src:
        if src.format == "JPEG" and src.getexif().get(274, 1) == 1 and src.mode in ("RGB", "L"):
            source = str(item.path)
        else:
            oriented = ImageOps.exif_transpose(src)
            oriented.thumbnail((math.ceil(iw * 5), math.ceil(ih * 5)), Image.Resampling.LANCZOS)
            rgba = oriented.convert("RGBA")
            rgb = Image.new("RGB", rgba.size, "white")
            rgb.paste(rgba, mask=rgba.getchannel("A"))
            data = io.BytesIO()
            rgb.save(data, "JPEG", quality=94, subsampling=0)
            data.seek(0)
            source = ImageReader(data)
        pdf.drawImage(source, x + (w-iw)/2, y + foot + (h-foot-ih)/2, iw, ih)
    pdf.setLineWidth(.45)
    pdf.setStrokeGray(.42)
    pdf.rect(x, y, w, h)
    pdf.setLineWidth(.27)
    pdf.setStrokeGray(.78)
    pdf.line(x, y+foot, x+w, y+foot)
    pdf.setFillGray(.22)
    pdf.setFont("Helvetica", 6.8)
    pdf.drawString(x+3.5, y+3, fit_text(caption(item), w - 27, 6.8))
    pdf.setFillGray(.36)
    pdf.setFont("Helvetica", 6.5)
    pdf.drawRightString(x+w-3.5, y+3, f"{serial:03}")


def render(items, output, spec):
    capacity = spec.rows * spec.columns
    pages = ([items[i:i+capacity] for i in range(0, len(items), capacity)]
             if spec.grid else paginate(items, spec))
    serial = 0
    for start in range(0, len(pages), spec.limit):
        title = f"Screenshot Sheets - Batch {start // spec.limit + 1:02}"
        filename = title + ".pdf"
        pdf = Canvas(str(output / filename), pagesize=(spec.width, spec.height), pageCompression=1)
        pdf.setTitle(title)
        part = pages[start:start+spec.limit]
        for number, page in enumerate(part, 1):
            for slot, entry in enumerate(page):
                serial += 1
                if spec.grid:
                    draw_grid(pdf, entry, slot, serial, spec)
                else:
                    draw(pdf, entry, serial, spec)
            page_labels(pdf, spec, filename, number, len(part))
            pdf.showPage()
        pdf.save()
    return len(pages)


def generate(paths, destination, photos_batch=False, keep_duplicates=False, preset=None, settings=None):
    options = DEFAULTS | (settings or {})
    if preset is not None:
        options["layout"] = preset
    spec = PrintLayout(options)
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="screenshot-input-") as temp:
        items, duplicates, skipped_photos = collect(paths, Path(temp), photos_batch, keep_duplicates)
        stage = Path(tempfile.mkdtemp(prefix=".sheets-", dir=destination))
        try:
            pages = render(items, stage, spec)
            name = f"{datetime.now():%Y-%m-%d %H.%M.%S} - {len(items)} screenshots - {stage.name[8:]}"
            final = destination / name
            stage.rename(final)
        finally:
            if stage.exists():
                shutil.rmtree(stage)
    return final, len(items), pages, duplicates, sum(i.when is None for i in items), skipped_photos


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--photos-batch", action="store_true")
    parser.add_argument("--keep-duplicates", action="store_true")
    parser.add_argument("--layout", choices=("grid", "landscape"))
    parser.add_argument("--out", type=Path, help="Save to this directory instead of iCloud Drive → Screenshot Sheets.")
    parser.add_argument("--settings", type=Path, default=SETTINGS, help="Read print settings from this JSON file.")
    parser.add_argument("--edit-settings", action="store_true", help="Open persistent print settings in TextEdit on macOS.")
    parser.add_argument("paths", type=Path, nargs="*")
    args = parser.parse_args()
    try:
        if args.edit_settings:
            edit_settings()
            sys.exit()
        if not args.paths:
            parser.error("Choose at least one image, folder, or ZIP.")
        options = read_settings(args.settings)
        try:
            import pillow_heif
        except ImportError:
            pass  # PNG/JPEG work without the optional HEIF decoder.
        else:
            pillow_heif.register_heif_opener()
        destination = args.out if args.out is not None else default_destination()
        folder, images, pages, duplicates, unknown, skipped = generate(
            args.paths, destination, args.photos_batch, args.keep_duplicates, args.layout, options
        )
        summary = f"{images} screenshots · {pages} pages · {math.ceil(pages / options['pages_per_pdf'])} PDF(s) · {duplicates} duplicates skipped · {unknown} unknown dates"
        if skipped:
            summary += f" · {skipped} Photos items skipped because a single still image was unavailable"
        print(summary)
        print(folder)
    except Exception as exc:
        sys.exit(f"Screenshot Sheets: {exc}")
