using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace EXACTLY.Models
{
    internal class Entry
    {
        public ObservableCollection<Record> _Dataset { get; set; }

        public Entry()
        {
        }
    }
}