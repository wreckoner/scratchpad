# scratchpad

A collection of standalone Python utilities. Each script can be run on its
own; Python and external requirements vary by script.

## Setup

The space scanner and hardware information viewer use only Python's standard
library. To install the Python packages used by the PDF OCR and mouse-pointer
typing scripts, run:

```text
python -m pip install -r requirements.txt
```

The PDF OCR script also requires the Tesseract OCR engine and Poppler command
line tools. The mouse-pointer typing script needs an interactive desktop
session and may require OS-specific permissions for mouse and keyboard
control.

## Scripts

### Hardware information (`kitinspect.py`)

Open a cross-platform Tkinter window with system, processor, memory, graphics,
storage, network, and available temperature-sensor information:

```text
python kitinspect.py
```

It uses only Python's standard library. The hardware details shown depend on
what the operating system exposes.

### PDF OCR (`pdf_to_txt.py`)

Extract text from a scanned PDF and save it as a text file:

```text
python pdf_to_txt.py --input scanned.pdf --output extracted.txt
```

The script uses the Python packages in `requirements.txt`, plus the Tesseract
OCR engine and Poppler. Its Tesseract executable path is set in the script to
`C:\Program Files\Tesseract-OCR\tesseract.exe`; update `tesseract_cmd` in
`pdf_to_txt.py` if Tesseract is installed elsewhere. If Poppler is not on
`PATH`, pass the path to its `bin` folder with `--poppler`:

```text
python pdf_to_txt.py -i scanned.pdf -o extracted.txt --poppler C:\poppler\bin
```

### Space scanner (`space_scanner.py`)

Print a directory tree with total sizes:

```text
python space_scanner.py [directory] [options]
```

The directory defaults to the current directory. Files are omitted from the
tree by default, but are included in directory size totals.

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

### Type at the mouse pointer (`write_to_pointer.py`)

Enter text when prompted. The script waits five seconds, then clicks at the
current mouse pointer location and types the text:

```text
python write_to_pointer.py
```

Move the pointer to the intended input field during the five-second delay.
