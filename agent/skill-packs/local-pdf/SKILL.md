---
name: local-pdf
description: "Read local PDFs and scans on this machine: text, tables, formulas and pictures of pages, with the OCR model that Local Coworker installs. Use for a scanned, photographed or badly copied PDF, or to pull a table out of one."
license: MIT
metadata:
  hermes:
    requires_model: [tools]
---

# Local PDF work

Nothing here leaves the machine. To create, merge, fill in or edit a PDF use the `pdf` skill.

## Look first

```bash
pdfinfo FILE.pdf                       # pages, size, whether it is locked
pdftotext -layout FILE.pdf - | head -60
```

If that text is complete and in order, work with it: it is faster and more exact than OCR. Add `-f 3 -l 7` for some pages.

## Read scans, tables and formulas with OCR

When the text is empty, garbled or out of order, use the OCR model:

```bash
"$HERMES_HOME/bin/read-document" FILE.pdf                         # every page
"$HERMES_HOME/bin/read-document" FILE.pdf --pages 3-7,12          # some pages
"$HERMES_HOME/bin/read-document" SCAN.png --as table              # text (default), table or formula
```

It prints the path of a Markdown file. Read that file with `read_file`, only the part you need. Allow a few seconds for each page, longer when the graphics card is busy, and give the terminal call a timeout that fits a long document. PNG and JPEG pictures work too.

If the program is missing, tell the user that `local-coworker add reader` installs it. Until then `pdftoppm -r 150 -png -f 3 -l 3 FILE.pdf page` turns a page into a picture, which a model that reads images can look at.

## Before you answer

- Give the page number with everything you quote.
- Compare numbers and table headers with a picture of the page when a decision depends on them. OCR can misread a digit.
- Say which words were unclear. Do not guess them.
- Leave the original file as it is. Write results to a new file.
- When the PDF is locked, ask the user for the password. Do not look for one.
