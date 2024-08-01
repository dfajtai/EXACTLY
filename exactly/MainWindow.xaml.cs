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


namespace exactly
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
                _output.ScrollToEnd();
            }));
        }

        public override void Write(string value)
        {
            base.Write(value);
            _output.Dispatcher.BeginInvoke(new Action(() =>
            {
                _output.AppendText(value);
                _output.ScrollToEnd();
            }));
        }

        public override Encoding Encoding
        {
            get { return Encoding.UTF8; }
        }
    }


    /// <summary>
    /// Interaction logic for MainWindow.xaml
    /// </summary>



    public partial class MainWindow : Window
    {

        public MainWindow()
        {
            
            InitializeComponent();
            Console.SetOut(new TextBoxWriter(ConsoleTextBox));

            string fileName = @"C:\Users\danie\source\repos\EXACTLY\exactly\sample\fejléc.xlsx";

            ExcelReader eh = new ExcelReader(fileName);
            
        }
    }
}
