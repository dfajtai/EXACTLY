using System.ComponentModel.DataAnnotations;
using System.Runtime.InteropServices.JavaScript;



namespace EXACTLY.ViewModels
{
    using EXACTLY.Generators;

    public partial class MainViewModel : ViewModelBase
    {
        private int _count;
        
        [ObservableProperty]
        //[ThrottledObservableProperty(500)]
        [NotifyCanExecuteChangedFor(nameof(LoginCommand))]
        private string? _userName;

        [ObservableProperty]
        [NotifyCanExecuteChangedFor(nameof(LoginCommand))]
        private string? _password;

        [ObservableProperty]
        private string _greeting = "Welcome to Avalonia!";

        partial void OnGreetingChanged(string value)
        {
            //_count++;
        }


        [RelayCommand(CanExecute = nameof(CanLogin))]
        private async Task Login()
        {
            _count++;
            await Task.Delay(TimeSpan.FromSeconds(3)).ConfigureAwait(false);

            Greeting = $"Login Success {_count}";
        }

        private bool CanLogin() => !string.IsNullOrEmpty(UserName) && !string.IsNullOrEmpty(Password);

        [RelayCommand]
        private void SetGreeting(string name)
        {
            Greeting = $"Welcome, {name}, to Avalonia";
        }
    }

}
