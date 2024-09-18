using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace EXACTLY.ViewModels;

public partial class HomePageViewModel: ViewModelBase
{
    [ObservableProperty]
    private string name;

    public HomePageViewModel()
    {
        name = "Bob";
    }

    [RelayCommand]
    private void Test(string name) {
        logger.Information("Yo " + name);
    }
}