using DocumentFormat.OpenXml.Packaging;
using DocumentFormat.OpenXml.Spreadsheet;
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using DocumentFormat.OpenXml.Office.PowerPoint.Y2021.M06.Main;
using DocumentFormat.OpenXml.Wordprocessing;

namespace exactly.CORE
{


    internal class ExcelReader
    {
        private string filePath;
        private object excelData;

        private Dictionary<string, Sheet> sheetDict;
        private SpreadsheetDocument document;

        private bool initializted;

        public string FilePath
        {
            get => filePath;
            set => filePath = value;
        }

        public object ExcelData => excelData;

        public ExcelReader(string filePath)
        {
            this.filePath = filePath;
            this.excelData = null;
            this.sheetDict = new Dictionary<string, Sheet>();
            this.initializted = false;
            
            this.ReadSheets();
        }


        private static Sheets? GetAllWorksheets(string fileName, out SpreadsheetDocument document)
        {
            Sheets? sheets = null;

            document = SpreadsheetDocument.Open(fileName, false);
            sheets = document?.WorkbookPart?.Workbook.Sheets;
            
            return sheets;
        }



        public void ReadSheets()
        {
            try
            {
                var sheets = ExcelReader.GetAllWorksheets(this.filePath, out this.document);

                if (sheets != null)
                {
                    foreach (var sheet in sheets.OfType<Sheet>())
                    {
                        this.sheetDict[sheet.Name] = sheet;

                        Console.WriteLine(sheet.Name);
                        List<string>? header = this.GetColumnHeaders(sheet.Name);

                        if (header!=null)
                        {
                            Console.WriteLine(string.Join(",",header));
                        }

                        
                    }
                    this.initializted = true;
                }

                
            }
            catch (Exception e)
            {
                Console.WriteLine(e);
                throw;
            }
            

            
        }
        private static string GetExcelColumnName(int columnNumber)
        {
            int dividend = columnNumber;
            string columnName = String.Empty;
            int modulo;

            while (dividend > 0)
            {
                modulo = (dividend - 1) % 26;
                columnName = Convert.ToChar(65 + modulo).ToString() + columnName;
                dividend = (dividend - modulo) / 26;
            }

            return columnName;
        }

        private string GetCellValue(Cell cell)
        {
            if (cell == null || cell.CellValue == null)
                return string.Empty;

            string value = cell.CellValue.InnerText;

            if (cell.DataType != null && cell.DataType.Value == CellValues.SharedString)
            {
                return this.document.WorkbookPart.SharedStringTablePart.SharedStringTable.Elements<SharedStringItem>()
                    .ElementAt(int.Parse(value)).InnerText;
            }

            return value;
        }

        private int GetColumnIndex(string cellReference)
        {
            if (string.IsNullOrEmpty(cellReference))
                return -1;

            int columnIndex = 0;
            foreach (char ch in cellReference)
            {
                if (char.IsLetter(ch))
                {
                    columnIndex *= 26;
                    columnIndex += (ch - 'A' + 1);
                }
                else
                {
                    break;
                }
            }
            return columnIndex; // Convert 1-based to 0-based index
        }

        private List<string>? GetColumnHeaders(string sheetName)
        {
            List<string>? headers = new List<string>();

            WorkbookPart workbookPart = document.WorkbookPart;
            Sheet sheet = workbookPart.Workbook.Sheets.Elements<Sheet>()
                .FirstOrDefault(s => s.Name == sheetName);

            if (sheet == null)
            {
                throw new ArgumentException("Sheet with specified name does not exist.");
            }

            WorksheetPart worksheetPart = (WorksheetPart)workbookPart.GetPartById(sheet.Id);
            SheetData sheetData = worksheetPart.Worksheet.Elements<SheetData>().First();
            Row headerRow = sheetData.Elements<Row>().FirstOrDefault();

            if (headerRow != null)
            {
                foreach (Cell cell in headerRow.Elements<Cell>())
                {
                    string cellValue = GetCellValue(cell);
                    int columnIndex = GetColumnIndex(cell.CellReference);
                    string columnName = GetExcelColumnName(columnIndex);

                    headers.Add($"{columnName}: {cellValue}");
                }
            }

            return headers;
        }


        public void ReadData()
        {
            
        }
    }
}
