# Tutorial: one workbook, a sheet per month

Some people keep a year in one workbook, with a new sheet for every month. Here the
**sheets are the versions**. The workbook is invented (`sales_2024.xlsx`, sheets `2024-01`
to `2024-03`, columns *Order*, *Customer*, *Qty*, *Price* and *Total*, where *Total* is a
formula). The screenshots are made by `scripts/make_screenshots.py`.

## 1. Add the workbook

Choose the file with **Add versions…**. Because it has several sheets the window offers
three ways to read it:

* **One table** (the usual way): the file is one version, one sheet is read.
* **Several tables**: each ticked sheet is a table of its own (for example *Staff* and
  *Orders* in one file).
* **The sheets are the versions of one table**: the way used here. Tick the sheets that
  should become versions (all three); they are ordered by their names when these are dates.

![One workbook, several sheets](screenshots/sheets-01-add-versions.png)

## 2. Check the columns

The key is *Order*. *Customer* is ticked as the row name, so rows are shown as
`Delta (Order="O-4")`. Columns with a **ƒ** hold formulas: EXACTLY compares the results
Excel saved in the file, not the formulas, and marks those columns so a changed value is
known to be a result.

![Checking the columns](screenshots/sheets-02-columns.png)

## 3. The versions

Each sheet is a version; its name is the label. The *Sheet* column shows where it came
from.

![Three versions from three sheets](screenshots/sheets-03-versions.png)

## 4. February against January

Delta's order is new, and Bolt's price rose, which also changed its Total (marked ƒ).

![Changes between two sheets](screenshots/sheets-04-changes.png)

## 5. Chart a computed column

The chart can draw any numeric column, also a computed one: here *Total* per order.

![The Total of each order](screenshots/sheets-05-chart.png)

## 6. April: a new sheet appears

You add the sheet `2024-04` to the workbook and save it. The catalog knows this workbook
follows its sheets, so it sees a new sheet and shows the row as changed.

![A new sheet in the followed workbook](screenshots/sheets-06-catalog-new-sheet.png)

**Check and update** stores the new sheet as the next version; nothing already stored is
touched.

![Four versions](screenshots/sheets-07-versions-after-update.png)
