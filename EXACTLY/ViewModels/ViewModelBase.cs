using CommunityToolkit.Mvvm.ComponentModel;
using System.Collections.Generic;
using System;
using EXACTLY.Models;
using System.Linq;
using Serilog;
using System.Runtime.Serialization;

namespace EXACTLY.ViewModels
{
    public class ViewModelBase : ObservableObject
    {
        public static IEnumerable<Enum> FieldDataTypeValues { get; } = Enum.GetValues(typeof(FieldDataType)).Cast<Enum>();
        protected ILogger logger;

        

        public ViewModelBase()
        {
            ObjectIDGenerator gen = new ObjectIDGenerator();


            logger = Log.ForContext(this.GetType().Name, this.GetType());
            logger.Information(this.GetType().Name + " [" + this.GetHashCode()+"]");
        }
    }
}
