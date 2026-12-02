# Screenshot Sheets

![Screenshot Sheets contact sheet with portrait, wide and tall screenshots](preview.png)

Turn a folder, ZIP, or Photos selection into dated screenshot cutouts. Files are processed locally. By default, the Mac app saves PDFs in iCloud Drive → Screenshot Sheets.

## macOS

With Python 3.11+ installed, run `bash install-mac.sh`. Open **Screenshot Sheets** from ~/Applications with images selected in Photos, or drop files, folders, or ZIPs onto the app. Choose **Print Settings…** to edit your saved settings in TextEdit, then save and start the export again.

## Command line

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python sheets.py --out ./exports --settings ./print-settings.json ./screenshots.zip
```

## Print settings

The Mac app creates `~/Library/Application Support/Screenshot Sheets/settings.json`. A custom file can contain any subset of these settings.

| Setting | Default | Values |
| --- | --- | --- |
| `layout` | `"grid"` | `"grid"` or `"landscape"` (wide captures span columns and can stack) |
| `paper_size` | `"legal"` | `"legal"`, `"letter"`, `"a4"` |
| `orientation` | `"auto"` | `"auto"`, `"portrait"`, `"landscape"` |
| `margins_inches` | `null` | Four numbers in top, right, bottom, left order. Automatic margins are 0.25 inches for grid and 0.5 inches for the spanning layout. |
| `header`, `footer` | `""` | Optional single-line text |
| `rows`, `columns` | `4`, `4` | Positive integers for the grid layout |
| `pages_per_pdf` | `20` | Maximum pages in each PDF |

Each page includes its PDF filename and a page count such as `1 of 20`. Numbering restarts for each PDF. Screenshot sequence numbers continue across PDFs.

The grid fits the entire image inside its cell at its original aspect ratio and applies EXIF orientation. Extra-wide or very tall screenshots can print small in a dense grid. Use fewer rows or columns for larger cutouts, or try the spanning layout for mixed batches of portrait and wide images. Dates come from available Photos, image, or filename metadata. Undated images sort last.
