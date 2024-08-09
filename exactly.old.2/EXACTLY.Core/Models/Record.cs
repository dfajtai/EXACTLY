using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace EXACTLY.Core.Models
{
    public class Record
    {
        public ObservableCollection<ParsedField> RecordData { get; set; }

        public Record()
        {
            this.RecordData = new ObservableCollection<ParsedField>();
        }

        public string ToSQLCommand()
        {
            string SQLCommand = "";
            return SQLCommand;
        }
    }
}