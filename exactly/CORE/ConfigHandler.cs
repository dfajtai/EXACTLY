using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace exactly.CORE
{
    internal class ConfigHandler
    {
        private string uniqueSecret;
        private bool hasPassword;

        private string storeDir;

        private Dictionary<string, string> templatePaths;
        private Dictionary<string, Field> fileds;
        private Field keyField;


        public ConfigHandler()
        {
            uniqueSecret = string.Join("", Enumerable.Repeat(0, 16).Select(n => (char)new Random().Next(127)));
            hasPassword = false;

            storeDir = "";
            templatePaths = new Dictionary<string,string>();

            fileds = new Dictionary<string, Field>();
            //keyField = new Field();
        }

        public static ConfigHandler InitFromExcel(string excelPath)
        {
            var config = new ConfigHandler();
            return config;
        }




    }
}
