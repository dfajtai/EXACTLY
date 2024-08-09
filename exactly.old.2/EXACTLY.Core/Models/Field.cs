using DocumentFormat.OpenXml.Wordprocessing;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using EXACTLY.Core.Enums;

namespace EXACTLY.Core.Models
{
    public class Field : FieldDefinition
    {
        public string? RawValue { get; private set; }

        public object? ParsedValue { get; private set; }

        public bool IsParsed { get; private set; }

        public Field() : base()
        {
            this.RawValue = "";
            this.IsParsed = false;
            this.ParsedValue = null;
        }

        public Field(FieldDefinition fd) : base(colName: fd.ColName, colLabel: fd.ColLabel, name: fd.Name, type: fd.Type, label: fd.Label, description: fd.Description, unit: fd.Unit, isKey: fd.IsKey, isIgnored: fd.IsIgnored)
        {
            this.RawValue = "";
            this.IsParsed = false;
            this.ParsedValue = null;
        }

        private string PreFormatData(string rawData)
        {
            var formattedData = rawData;
            if (this.Type != FieldDataType.String && this.Type != FieldDataType.Boolean && this.Type != FieldDataType.DateTime)
            {
                // Regular expression to remove units and whitespace
                formattedData = Regex.Replace(rawData, @"[^\d.-]", string.Empty);
            }
            return formattedData;
        }

        private object ValueParsing(string rawData, string typeString)
        {
            object parsedVal = null;
            if (Enum.TryParse(typeString, out FieldDataType parsedType))
            {
                this.Type = parsedType;

                string formattedData = PreFormatData(rawData);

                switch (parsedType)
                {
                    case FieldDataType.Integer:
                        if (long.TryParse(formattedData, out long intValue))
                            return intValue;
                        break;

                    case FieldDataType.Float:
                        if (double.TryParse(formattedData, out double floatValue))
                            return floatValue;
                        break;

                    case FieldDataType.String:
                        return formattedData;

                    case FieldDataType.Boolean:
                        if (bool.TryParse(formattedData, out bool boolValue))
                            return boolValue;
                        break;

                    case FieldDataType.DateTime:
                        if (DateTime.TryParse(formattedData, out DateTime dateTimeValue))
                            return dateTimeValue;
                        break;

                    default:
                        throw new ArgumentException($"Unsupported data type: {parsedType}");
                }

                throw new ArgumentException($"Conversion failed for data type: {parsedType} and raw data: {rawData}");
            }
            else
            {
                throw new ArgumentException($"Invalid data type: {typeString}");
            }
        }

        public void ParseValue()
        {
            this.ParseValue(this.RawValue);
        }

        public void ParseValue(string rawValue)
        {
            this.ParseValue(rawValue, this.Type.ToString());
        }

        public void ParseValue(string rawValue, string typeString)
        {
            try
            {
                this.RawValue = rawValue;
                object parsedValue = this.ValueParsing(this.RawValue, typeString);
                this.IsParsed = true;
                this.ParsedValue = parsedValue;
            }
            catch (Exception ex)
            {
                Console.WriteLine(ex.Message);
            }
        }
    }
}