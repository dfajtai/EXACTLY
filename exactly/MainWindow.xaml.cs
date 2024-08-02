using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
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
using DocumentFormat.OpenXml.Packaging;
using DocumentFormat.OpenXml.Spreadsheet;
using exactly.CORE;
using exactly.GUI;
using exactly.Properties;
using Microsoft.Win32;

namespace exactly
{
    /// <summary>
    /// Interaction logic for MainWindow.xaml
    /// </summary>
    public partial class MainWindow : Window
    {
        public static ConsoleWindow consoleWindow;

        public MainWindow()
        {
            InitializeComponent();
            this.Left = Settings.Default.MainWindowLeft;
            this.Top = Settings.Default.MainWindowTop;
            this.Width = Settings.Default.MainWindowWidth;
            this.Height = Settings.Default.MainWindowHeight;
            this.WindowState = Settings.Default.MainWindowWindowState;

            consoleWindow = new ConsoleWindow();
            consoleWindow.Hide();
        }

        protected override void OnClosing(System.ComponentModel.CancelEventArgs e)
        {
            MainWindow.consoleWindow.ForceClose();

            Settings.Default.MainWindowLeft = this.Left;
            Settings.Default.MainWindowTop = this.Top;
            Settings.Default.MainWindowWidth = this.Width;
            Settings.Default.MainWindowHeight = this.Height;
            Settings.Default.MainWindowWindowState = this.WindowState;

            Settings.Default.Save();

            base.OnClosed(e);
        }
    }
}