using Avalonia;
using Avalonia.Controls;
using Avalonia.Markup.Xaml;
using EXACTLY.ViewModels;
using System.Threading.Tasks;

namespace EXACTLY.Views;

public partial class HomePageView : UserControl
{
    public HomePageView()
    {
        InitializeComponent();
        CreateChildControl();


    }

    private void CreateChildControl()
    {
        // Instantiate the child control
        var childControl = new FieldDefinitionView();

        // Set its DataContext (either the same as the parent or a different ViewModel)
        childControl.DataContext = new FieldDefinitionViewModel();

        // Set it to the ContentControl
        this.ChildHost.Content = childControl;

    }
}