# Tutorial: a monthly staff list

You get the staff list as an Excel file at the end of every month. This walk-through stores
four months, reads what changed from one month to the next, finds rows, draws the salaries,
and then adds May. The workbooks are invented (`employees_2024-01.xlsx` to
`employees_2024-04.xlsx`, columns *Id*, *Name*, *Dept*, *Salary*); the screenshots are made
by `scripts/make_screenshots.py`, so they match the program.

## 1. Start

Nothing is open yet, so only the Catalog and the Log are active; the other pages are grey.
The Catalog is the home page: it lists your projects. Press **Add versions…** (the program
asks where to save the project when you store the first version).

![The program just started](screenshots/staff-01-welcome.png)

## 2. Add the four months

Choose the four files. They are put in the order they were saved, and the label of each is
the day it was saved (change the order or the labels if you want). The dataset (the table
these versions belong to) is named after the files: `employees`. "Check the columns first"
is ticked because this table is new.

![Adding four versions](screenshots/staff-02-add-versions.png)

## 3. Say what the columns mean

The program suggests a type for every column. You only need to check the key, the column
that identifies a row (`Id`: it never repeats, so a row is followed by it even if it moves
or the list is sorted differently).

Two optional choices make the results easier to read:

* **Part of the row name**: a person is easier to recognise by name than by `E002`. Tick
  *Name* and then *Dept*; the numbers in the *Row name* column give their order.
* **Searched when no column is chosen**: untick it for columns a text search should skip
  (here the `Id`).

![Checking the columns](screenshots/staff-03-columns.png)

## 4. The versions

The four versions are stored. The line above the list shows the workbook the program
follows (the newest file) and whether it is up to date. The steps at the top tell what
comes next.

![Four versions](screenshots/staff-04-versions.png)

## 5. What changed in March

Select a version and press **Show changes** (or use the two lists on the Changes page to
compare any two). March against February: Dénes Tóth left, Béla Nagy moved from IT to
Finance, Anna Kovács and Ferenc Kiss got a raise. The rows carry the row name you chose,
with the key in brackets; open a row to see the old and the new value of every changed
cell. The box at the right of the table searches these rows, in all columns or in one.

![Changes between February and March](screenshots/staff-05-changes.png)

## 6. Narrow it with a filter

**Filter…** keeps only the rows that match conditions: here *Dept equals Sales* AND
*Salary at least 460000*. Conditions are joined by AND / OR, each can be turned around
with NOT, and a column can be matched against a list or a range. A modified row is kept
if its old or its new version matches.

![The filter](screenshots/staff-06-filter.png)

Only Ferenc Kiss is left (his salary rose from 450 000 to 470 000).

![Changes, filtered](screenshots/staff-07-changes-filtered.png)

## 7. Find rows

The Search page looks at one version. *Find text* looks for a text in the columns that are
searched, or only in the column you pick with the *in* list; the filter below it narrows
further. Here: who is in Sales in February?

![Search](screenshots/staff-08-search.png)

## 8. Draw the salaries

The Chart page draws a numeric column over the versions, one curve per row (named with the
row name). *Biggest changes* chooses the curves that moved most; you can also pick rows in
the list, draw the average or the sum, and save the picture as SVG or the numbers as CSV.

![Salaries over four months](screenshots/staff-09-chart.png)

## 9. May arrives

The Catalog lists the project and the workbook it follows. When you open the file in May
and save it again, the catalog notices: the row turns yellow, "changed".

![The catalog](screenshots/staff-10-catalog.png)
![The followed workbook has changed](screenshots/staff-11-catalog-changed.png)

**Check and update** stores a new version (the day the file was saved is its label); the
project that is open shows it at once. **Check and update all** does this for every project
in the list, and the command line `exactly update --all` does it in a scheduled task.

![Five versions](screenshots/staff-12-versions-after-update.png)
