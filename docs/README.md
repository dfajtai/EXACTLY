# EXACTLY documentation

Start with the [project README](../README.md) for what EXACTLY is, how to install it and the
command line. This folder holds the longer, hands-on material.

## Tutorials

Both walk through the real window, step by step, with screenshots.

| Tutorial | You will learn |
|---|---|
| [A monthly staff list](tutorial-staff-list.md) | One workbook per month as versions: add versions, define the key and columns, read the changes, filter and search rows, draw a chart, track the next file from the catalog. |
| [One workbook, a sheet per month](tutorial-monthly-sheets.md) | Sheets as versions: add sheets, ignore a computed column, follow a new sheet with the catalog. |

## Other documents

- [ARCHITECTURE.md](../ARCHITECTURE.md): layers, modules and the project file format.
- [CHANGELOG.md](../CHANGELOG.md): what changed in each version.

## Screenshots

The images in [screenshots/](screenshots/) are generated from the real application on
invented data, so they stay in step with the program. To rebuild them (needs a display and
a Python with tkinter):

```bash
PYTHONPATH=. python3 scripts/make_screenshots.py docs/screenshots [staff|sheets]
```

`staff` or `sheets` rebuilds only that tutorial's images; leave it out for both.
