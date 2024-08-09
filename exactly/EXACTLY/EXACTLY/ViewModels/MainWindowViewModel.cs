namespace EXACTLY.ViewModels;

public partial class MainWindowViewModel: ViewModelBase
{
    [ObservableProperty] 
    private bool _isPaneOpen = true;

    [RelayCommand]
    private void TriggerPane()
    {
        IsPaneOpen = !_isPaneOpen;
    }
}