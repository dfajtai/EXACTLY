using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace exactly.Models
{
    public class ParsedField
    {
        public FieldDefinition? Field { get; set; }
        public object Value { get; set; }

        public ParsedField()
        {
        }
    }
}