using System;
using System.Collections.Generic;
using System.Linq;
using System.Runtime.CompilerServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows.Media.Animation;

namespace exactly.Models
{
    public enum FieldDataType
    {
        Integer,
        Float,
        String,
        DateTime,
        Boolean,
    }

    public class FieldDefinition
    {
        public string? ColName { get; set; }  // column title/name in excel

        public string? ColLabel { get; set; }// column label in excel

        public string Name { get; set; } // name in database

        public FieldDataType? Type { get; set; } // data type for input and database dtype

        public string? Label { get; set; }  // placeholder/label in reports

        public string? Description { get; set; } // description of the column

        public string? Unit { get; set; }  // unit might or might not stored in the raw data ...

        public bool IsKey { get; set; } // represents whether or not the Filed is a KEY

        public bool IsIgnored { get; set; } // represents whether or not the Field is stored in the DATABASE

        public FieldDefinition()
        {
        }

        public FieldDefinition(string colName, string colLabel, FieldDataType? type, bool isKey = false, bool isIgnored = false) : this(colName, colLabel, colName, type, colName, "", "", isKey, isIgnored)
        {
            this.ColName = colName;
            this.ColLabel = colLabel;
            this.Type = type;
            this.IsKey = isKey;
        }

        public FieldDefinition(string colName, string colLabel, string name, FieldDataType? type, string label, string description, string unit, bool isKey = false, bool isIgnored = false)
        {
            this.ColName = colName;
            this.ColLabel = colLabel;
            this.Name = name;
            this.Type = type;

            this.Label = label;
            this.Description = description;
            this.Unit = unit;

            this.IsKey = isKey;
            this.IsIgnored = isIgnored;
        }
    }
}