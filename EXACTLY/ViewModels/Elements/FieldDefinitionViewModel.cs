using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using EXACTLY.Models;
using ExcelDataReader.Log;
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace EXACTLY.ViewModels
{
    public partial class FieldDefinitionViewModel: ViewModelBase
    {
        private FieldDefinition _fieldDefinition;
        public FieldDefinition FieldDefinition
        {
            get => _fieldDefinition;
            set
            {
                _fieldDefinition = value;
                InitializeFromModel(); // Sync model data to ViewModel properties
            }
        }

        public FieldDefinitionViewModel()
        {
            _fieldDefinition = new FieldDefinition();
            InitializeFromModel();
            //logger.Information("[" + _fieldDefinition.GetHashCode() + "] " + _fieldDefinition.ToString());
        }

        public FieldDefinitionViewModel(FieldDefinition fieldDefinition)
        {
            _fieldDefinition = fieldDefinition;
        }


        [ObservableProperty]
        private string colName;

        partial void OnColNameChanged(string value) => _fieldDefinition.ColName = value;


        [ObservableProperty]
        private string colLabel;

        partial void OnColLabelChanged(string value) => _fieldDefinition.ColLabel = value;

        [ObservableProperty]
        private string name;

        partial void OnNameChanged(string value) => _fieldDefinition.Name = value;

        [ObservableProperty]
        private FieldDataType dataType;

        partial void OnDataTypeChanged(FieldDataType dataType) => _fieldDefinition.Type = _fieldDefinition.Type ?? FieldDataType.String;

        [ObservableProperty]
        private string label;

        partial void OnLabelChanged(string value) => _fieldDefinition.Label = value;


        [ObservableProperty]
        private string description;

        partial void OnDescriptionChanged(string value) => _fieldDefinition.Description = value;

        [ObservableProperty]
        private string unit;
        partial void OnUnitChanged(string value) => _fieldDefinition.Unit = value;

        [ObservableProperty]
        private bool isKey;
        partial void OnIsKeyChanged(bool value) => _fieldDefinition.IsKey = value;

        [ObservableProperty]
        private bool isIgnored;
        partial void OnIsIgnoredChanged(bool value) => _fieldDefinition.IsIgnored = value;

       
        public void InitializeFromModel()
        {
            ColName = _fieldDefinition.ColName;
            ColLabel = _fieldDefinition.ColLabel;
            Name = _fieldDefinition.Name;
            DataType = _fieldDefinition.Type ?? FieldDataType.String;
            Label = _fieldDefinition.Label;
            Description = _fieldDefinition.Description;
            Unit = _fieldDefinition.Unit;
            IsKey = _fieldDefinition.IsKey;
            IsIgnored = _fieldDefinition.IsIgnored;
        }

        [RelayCommand]
        private void Submit(FieldDefinition fieldDefinition) {
            //logger.Information(fieldDefinition.ToString());
            logger.Information("[" + fieldDefinition.GetHashCode() + "] " + _fieldDefinition.ToString());
        }
    }
}
