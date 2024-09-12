using CommunityToolkit.Mvvm.ComponentModel;
using EXACTLY.Models;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace EXACTLY.ViewModels
{
    public partial class FieldDefinitionViewModel:ObservableObject
    {
        /*
        public string? ColName { get; set; }  // column title/name in excel

        public string? ColLabel { get; set; }// column label in excel

        public string Name { get; set; } // name in database

        public FieldDataType? Type { get; set; } // data type for input and database dtype

        public string? Label { get; set; }  // placeholder/label in reports

        public string? Description { get; set; } // description of the column

        public string? Unit { get; set; }  // unit might or might not stored in the raw data ...

        public bool IsKey { get; set; } // represents whether or not the Filed is a KEY

        public bool IsIgnored { get; set; } // represents whether or not the Field is stored in the DATABASE
         
         */

        [ObservableProperty]
        private string colName;

        [ObservableProperty]
        private string colLabel;

        [ObservableProperty]
        private string name;

        [ObservableProperty]
        private FieldDataType dataType;

        [ObservableProperty]
        private string label;

        [ObservableProperty]
        private string description;

        [ObservableProperty]
        private string unit;

        [ObservableProperty]
        private bool isKey;

        [ObservableProperty]
        private bool isIgnored;


    }
}
