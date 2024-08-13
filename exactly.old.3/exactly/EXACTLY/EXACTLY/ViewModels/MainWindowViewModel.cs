namespace EXACTLY.ViewModels;

public partial class MainWindowViewModel: ViewModelBase
{
    [ObservableProperty] 
    private bool _isPaneOpen = false;

    [ObservableProperty] 
    private ViewModelBase _currentPage = new ConfigViewModel();

    [RelayCommand]
    private void TriggerPane()
    {
        IsPaneOpen = !IsPaneOpen;
    }
}