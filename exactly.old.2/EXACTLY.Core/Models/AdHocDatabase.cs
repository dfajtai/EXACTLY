using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace EXACTLY.Core.Models
{
    public class AdHocDatabase
    {
        public static ObservableCollection<Record> _Dataset { get; set; } = new ObservableCollection<Record>();

        public static ObservableCollection<Record> GetDataset()
        {
            return _Dataset;
        }

        public static void AddRecord(Record record)
        {
            _Dataset.Add(record);
        }

        public static void Flush() { 
            _Dataset.Clear();
        }
    }
}