# scratchpad
Miscellaneous scripts for now and then

## Space scanner

Display a directory tree with sizes:

```text
python space_scanner.py [directory] [options]
```

The directory defaults to the current directory. Files are omitted from the
tree by default, but are always included in directory size totals.

Options:

- `-f`, `--show-files`: include files in the tree.
- `-d N`, `--depth N`: limit displayed depth. `0` shows only the root; `-1`
  (default) shows all levels.
- `-q`, `--quiet`: suppress warnings for unreadable directories and files.
- `-s`, `--sort-by-size`: sort each folder's contents by size, largest first.

For example, show files up to two levels deep, sorted by size:

```text
python space_scanner.py . --show-files --depth 2 --sort-by-size
```

## Other scripts

### PDF OCR (`pdf_to_txt.py`)

Extract text from a scanned PDF with OCR and save it as a text file:

```text
python pdf_to_txt.py --input scanned.pdf --output extracted.txt
```

The script requires Tesseract OCR and Poppler in addition to the Python
packages in `requirements.txt`. It expects Tesseract at
`C:\Program Files\Tesseract-OCR\tesseract.exe` by default; update the
`tesseract_cmd` setting in the script if it is installed elsewhere. On Windows,
pass `--poppler` with the path to Poppler's `bin` folder if it is not already
available.

### Type at the mouse pointer (`write_to_pointer.py`)

Run the script and enter the text to type. It waits five seconds, then clicks
at the current mouse pointer location and types the entered text. Move the
pointer to the intended input field during the delay.
