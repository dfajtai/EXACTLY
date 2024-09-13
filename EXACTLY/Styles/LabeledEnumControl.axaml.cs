using Avalonia;
using Avalonia.Controls.Primitives;
using Avalonia.Markup.Xaml;
using EXACTLY.Models;
using System;
using System.Collections.Generic;
using System.Linq;

namespace EXACTLY;

public class LabeledEnumControl : TemplatedControl, ILabeledControl
{
    /// <summary>
    /// Key StyledProperty definition
    /// </summary>
    public static readonly StyledProperty<string> KeyProperty =
        AvaloniaProperty.Register<LabeledEnumControl, string>(nameof(Key));

    /// <summary>
    /// Gets or sets the Key property. This StyledProperty
    /// indicates ....
    /// </summary>
    public string Key
    {
        get => this.GetValue(KeyProperty);
        set => SetValue(KeyProperty, value);
    }


    /// <summary>
    /// Label StyledProperty definition
    /// </summary>
    public static readonly StyledProperty<string> LabelProperty =
        AvaloniaProperty.Register<LabeledEnumControl, string>(nameof(Label));

    /// <summary>
    /// Gets or sets the Label property. This StyledProperty
    /// indicates ....
    /// </summary>
    public string Label
    {
        get => this.GetValue(LabelProperty);
        set => SetValue(LabelProperty, value);
    }


    /// <summary>
    /// LabelColumnWidth StyledProperty definition
    /// </summary>
    public static readonly StyledProperty<double> LabelColumnWidthProperty =
        AvaloniaProperty.Register<LabeledEnumControl, double>(nameof(LabelColumnWidth), 150);

    /// <summary>
    /// Gets or sets the Width property. This StyledProperty
    /// indicates ....
    /// </summary>
    public double LabelColumnWidth
    {
        get => this.GetValue(LabelColumnWidthProperty);
        set => SetValue(LabelColumnWidthProperty, value);
    }


    public static readonly StyledProperty<Enum> SelectedEnumValueProperty =
    AvaloniaProperty.Register<LabeledEnumControl, Enum>(nameof(SelectedEnumValue));

    public static readonly StyledProperty<IEnumerable<Enum>> EnumValuesProperty =
        AvaloniaProperty.Register<LabeledEnumControl, IEnumerable<Enum>>(nameof(EnumValues));



    public Enum SelectedEnumValue
    {
        get => GetValue(SelectedEnumValueProperty);
        set => SetValue(SelectedEnumValueProperty, value);
    }

    public IEnumerable<Enum> EnumValues
    {
        get => GetValue(EnumValuesProperty);
        set => SetValue(EnumValuesProperty, value);
    }

    public void SetEnumValues<TEnum>() where TEnum : Enum
    {
        EnumValues = Enum.GetValues(typeof(TEnum)).Cast<Enum>();
    }
}