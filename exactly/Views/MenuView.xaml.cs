using System;
using System.Collections.Generic;
using System.Data;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Data;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Navigation;
using System.Windows.Shapes;

namespace exactly.GUI
{
    /// <summary>
    /// Interaction logic for MenuControl.xaml
    /// </summary>
    public partial class MenuControl : UserControl
    {
        public MenuControl()
        {
            InitializeComponent();
        }

        private void ToggleConsoleButton_Click(object sender, RoutedEventArgs e)
        {
            if (MainWindow.consoleWindow.IsVisible)
            {
                MainWindow.consoleWindow.Hide();
            }
            else
            {
                MainWindow.consoleWindow.Show();
                MainWindow.consoleWindow.Activate(); // Bring to the front if already open

                
            }
        }
    }
}
