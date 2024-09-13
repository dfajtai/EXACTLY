using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace EXACTLY.Models
{
    public class AdHocDatabase
    {
        public static ObservableCollection<AdHocRecord> _Dataset { get; set; } = new ObservableCollection<AdHocRecord>();

        public static ObservableCollection<AdHocRecord> GetDataset()
        {
            return _Dataset;
        }

        public static void AddRecord(AdHocRecord record)
        {
            _Dataset.Add(record);
        }

        public static void Flush() { 
            _Dataset.Clear();
        }
    }
}