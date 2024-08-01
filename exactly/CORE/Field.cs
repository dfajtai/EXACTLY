using System;
using System.Collections.Generic;
using System.Linq;
using System.Runtime.CompilerServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows.Media.Animation;


namespace exactly.CORE
{
    public enum FieldDataType
    {
        Integer,
        Float,
        String,
        DateTime,
        Boolean,
    }

    internal class Field
    {
        public string ColName
        {
            get => colName;
            set => colName = value;
        }

        public string ColLabel
        {
            get => colLabel;
            set => colLabel = value;
        }

        public string Name
        {
            get => name;
            set => name = value;
        }

        public FieldDataType Type
        {
            get => type;
            set => type = value;
        }

        public string Label
        {
            get => label;
            set => label = value;
        }

        public string Description
        {
            get => description;
            set => description = value;
        }

        public string Unit
        {
            get => unit;
            set => unit = value;
        }

        public bool IsKey
        {
            get => isKey;
            set => isKey = value;
        }

        public bool IsIgnored
        {
            get => isIgnored;
            set => isIgnored = value;
        }



        public object ParsedValue => parsedValue;

        private string colName; // column title/name in excel
        private string colLabel; // column label in excel

        private string name; // name in database
        private FieldDataType type; // data type for input and database dtype

        private string label; // placeholder/label in reports
        private string description; // description of the column
        private string unit; // unit might or might not stored in the raw data ...

        private string rawValue; // raw data value
        private object parsedValue;

        private bool isIgnored; // represents whether or not the Field is stored in the DATABASE
        private bool isKey; // represents whether or not the Filed is a KEY

        private bool isParsed;

        public Field(string colName, string colLabel, FieldDataType type, bool isKey = false, bool isIgnored = false) : this(colName, colLabel, colName,type,colName,"","",isKey,isIgnored)
        {

            this.colName = colName;
            this.colLabel = colLabel;
            this.type = type;
            this.isKey = isKey;
        }

        public Field(string colName, string colLabel, string name, FieldDataType type, string label, string description, string unit, bool isKey = false, bool isIgnored = false)
        {
            this.colName = colName;
            this.colLabel = colLabel;
            this.name = name;
            this.type = type;
            
            this.label = label;
            this.description = description;
            this.unit = unit;
            this.isKey = isKey;

            this.rawValue = "";
            this.isParsed = false;
            this.parsedValue = null;
        }



        private string PreFormatData(string rawData)
        {
            var formattedData = rawData;
            if (this.type != FieldDataType.String && this.type != FieldDataType.Boolean && this.type != FieldDataType.DateTime)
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
                this.type = parsedType;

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
            this.ParseValue(this.rawValue);
            
        }

        public void ParseValue(string rawValue)
        {
            this.ParseValue(rawValue, this.type.ToString());
            
        }



        public void ParseValue(string rawValue, string typeString){
            try
            {
                this.rawValue = rawValue;
                object parsedValue = this.ValueParsing(this.rawValue, typeString);
                this.isParsed = true;
                this.parsedValue = parsedValue;

            }
            catch (Exception ex)
            {
                Console.WriteLine(ex.Message);
            }
        }

    }
}
