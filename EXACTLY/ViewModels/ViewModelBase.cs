using CommunityToolkit.Mvvm.ComponentModel;
using System.Collections.Generic;
using System;
using EXACTLY.Models;
using System.Linq;

namespace EXACTLY.ViewModels
{
    public class ViewModelBase : ObservableObject
    {
        public static IEnumerable<Enum> FieldDataTypeValues { get; } = Enum.GetValues(typeof(FieldDataType)).Cast<Enum>();


        public ViewModelBase()
        {
            
        }
    }
}
