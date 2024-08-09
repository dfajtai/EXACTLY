using MvvmCross.ViewModels;
using EXACTLY.Core.ViewModels;
using System;
using System.Collections.Generic;
using System.Text;

namespace EXACTLY.Core
{
    public class App : MvxApplication
    {
        public override void Initialize()
        {
            RegisterAppStart<FieldDefinitionViewModel>();
        }
    }
}
