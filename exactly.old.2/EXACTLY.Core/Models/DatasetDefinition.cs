using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Data;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace EXACTLY.Core.Models
{
    public class DatasetDefinition
    {
        public static ObservableCollection<FieldDefinition> _FieldDefinitions { get; set; }

        public static ObservableCollection<FieldDefinition> GetFieldDefinitions()
        {
            return _FieldDefinitions;
        }

        public static void AddFieldDefinition(FieldDefinition fd)
        {
            _FieldDefinitions.Add(fd);
        }
    }
}