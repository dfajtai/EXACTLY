using System;
using System.Collections.Generic;
using System.IO;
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
using System.Windows.Shapes;

namespace exactly.GUI
{
    public class TextBoxWriter : TextWriter
    {
        private TextBox _output;

        public TextBoxWriter(TextBox output)
        {
            _output = output ?? throw new ArgumentNullException(nameof(output));
        }

        public override void Write(char value)
        {
            base.Write(value);
            _output.Dispatcher.BeginInvoke(new Action(() =>
            {
                _output.AppendText(value.ToString());
                _output.CaretIndex = _output.Text.Length;
                _output.ScrollToEnd();
            }));
        }

        public override void Write(string value)
        {
            base.Write(value);
            _output.Dispatcher.BeginInvoke(new Action(() =>
            {
                _output.AppendText(value);
                _output.CaretIndex = _output.Text.Length;
                _output.ScrollToEnd();
            }));
        }

        public override Encoding Encoding
        {
            get { return Encoding.UTF8; }
        }
    }

    /// <summary>
    /// Interaction logic for ConsoleWindow.xaml
    /// </summary>
    public partial class ConsoleWindow : Window
    {

        private bool _forceClose;
        public ConsoleWindow()
        {
            InitializeComponent();
            PositionWindow();
            // Redirect console output to the TextBox
            Console.SetOut(new TextBoxWriter(ConsoleTextBox));
        }

        private void PositionWindow()
        {
            var screenWidth = SystemParameters.PrimaryScreenWidth;
            var screenHeight = SystemParameters.PrimaryScreenHeight;
            this.Width = screenWidth / 2;
            this.Height = screenHeight*.9;
            this.Left = 0;
            this.Top = 0;
        }

        private void ClearConsoleButton_Click(object sender, RoutedEventArgs e)
        {
            ConsoleTextBox.Clear();
        }

        public void WriteToConsole(string message)
        {
            ConsoleTextBox.Dispatcher.BeginInvoke(new Action(() =>
            {
                ConsoleTextBox.AppendText(message + Environment.NewLine);
                ConsoleTextBox.ScrollToEnd();
            }));
        }

        protected override void OnClosing(System.ComponentModel.CancelEventArgs e)
        {
            if (!_forceClose)
            {
                e.Cancel = true; // Cancel the close operation
                this.Hide(); // Hide the window instead
            }
        }

        public void ForceClose()
        {
            _forceClose = true;
            this.Close();
        }

        private void TextChanged(object sender, TextChangedEventArgs e)
        {
            this.scrollviewer.ScrollToEnd();
        }
    }
}
