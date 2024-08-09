using MvvmCross.Commands;
using MvvmCross.ViewModels;
using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Text;


using EXACTLY.Core.Models;


namespace EXACTLY.Core.ViewModels
{
    public class FieldDefinitionViewModel : MvxViewModel
    {
        private ObservableCollection<FieldDefinition> _fieldDefinitions = new ObservableCollection<FieldDefinition>();

        public ObservableCollection<FieldDefinition> FieldDefinitions
        {
            get { return _fieldDefinitions; }
            set { SetProperty(ref _fieldDefinitions, value); }
        }
    

    }
}
