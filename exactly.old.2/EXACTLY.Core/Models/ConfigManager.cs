using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace EXACTLY.Core.Models
{
    internal class ConfigManager
    {
        private string uniqueSecret;
        private bool hasPassword;

        private string storeDir;

        private Dictionary<string, string> templatePaths;
        private Dictionary<string, FieldDefinition> fileds;
        private FieldDefinition keyField;

        public ConfigManager()
        {
            uniqueSecret = string.Join("", Enumerable.Repeat(0, 16).Select(n => (char)new Random().Next(127)));
            hasPassword = false;

            storeDir = "";
            templatePaths = new Dictionary<string, string>();

            fileds = new Dictionary<string, FieldDefinition>();
            //keyField = new Field();
        }

        public static ConfigManager InitFromExcel(string excelPath)
        {
            var config = new ConfigManager();
            return config;
        }
    }
}