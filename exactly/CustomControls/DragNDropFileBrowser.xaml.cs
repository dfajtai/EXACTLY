using Microsoft.Win32;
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
using System.Windows.Navigation;

namespace exactly.GUI
{
    /// <summary>
    /// Interaction logic for DragNDropFileBrowser.xaml
    /// </summary>
    public partial class DragNDropFileBrowser : UserControl
    {
        public string inputName;
        public string FileExtension { get; set; }
        public string FileFilter { get; set; }
        public string FilePath { get; set; }

        public string InputName
        {
            get => inputName;
            set
            {
                inputName = value;
                this.Title.Text = $"Define input path for '{value}'";
            }
        }

        public void UpdateParameters(string inputName = "Undefined", string fileExtension = "*.*", string fileFilter = "Any File (*.*)|*.* ", string filePath = "")
        {
            InputName = inputName;
            FileExtension = fileExtension;
            FilePath = filePath;
            FileFilter = fileFilter;
        }

        public DragNDropFileBrowser()
        {
            InitializeComponent();
        }

        public DragNDropFileBrowser(DragNDropFileBrowser d)
        {
            InitializeComponent();
            this.InputName = d.InputName;
            this.FileExtension = d.FileExtension;
            this.FilePath = d.FilePath;
            this.FileFilter = d.FileFilter;
        }

        public DragNDropFileBrowser(string inputName = "undefined", string fileExtension = "*.*", string fileFilter = "Any File (*.*)|*.* ", string filePath = "")
        {
            InitializeComponent();
            InputName = inputName;
            FileExtension = fileExtension;
            FilePath = filePath;
            FileFilter = fileFilter;
        }

        protected override void OnDragEnter(DragEventArgs e)
        {
            base.OnDragEnter(e);

            if (e.Data.GetDataPresent(DataFormats.FileDrop))
            {
                e.Effects = DragDropEffects.Copy;
            }
            else
            {
                e.Effects = DragDropEffects.None;
            }
        }

        protected override void OnDrop(DragEventArgs e)
        {
            base.OnDrop(e);

            if (e.Data.GetDataPresent(DataFormats.FileDrop))
            {
                string[] files = (string[])e.Data.GetData(DataFormats.FileDrop);
                // Find the first file with the desired extension

                string file = files.FirstOrDefault(f => Path.GetExtension(f).Equals(this.FileExtension.Replace("*.", "."), StringComparison.OrdinalIgnoreCase));

                if (file != null)
                {
                    this.tbInputPath.Text = file;
                    this.FilePath = file;
                }
                else
                {
                    this.tbInputPath.Text = "Invalid extension.";
                }
            }

            e.Handled = true;
        }

        private void BtnBrowse_OnClick(object sender, RoutedEventArgs e)
        {
            OpenFileDialog openFileDialog = new OpenFileDialog();
            if (this.FilePath != "")
            {
                openFileDialog.InitialDirectory = new FileInfo(this.FilePath).Directory.FullName;
                openFileDialog.FileName = Path.GetFileName(this.FilePath);
            }

            openFileDialog.DefaultExt = this.FileExtension;
            openFileDialog.Filter = this.FileFilter;

            if (openFileDialog.ShowDialog() == true)
            {
                this.tbInputPath.Text = openFileDialog.FileName;
                this.FilePath = openFileDialog.FileName;
            }
        }
    }
}