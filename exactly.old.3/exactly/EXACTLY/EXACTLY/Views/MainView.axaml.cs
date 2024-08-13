using Avalonia.Controls;
using Avalonia.Interactivity;

using Avalonia.Markup.Xaml;

namespace EXACTLY.Views
{
    public partial class MainView : UserControl
    {
        private void InitializeComponent()
        {
            AvaloniaXamlLoader.Load(this);
        }
        public MainView()
        {
            InitializeComponent();
        }
    }
}