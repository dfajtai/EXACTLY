using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.Primitives;
using EXACTLY.Models;
using System;
using System.ComponentModel;

namespace EXACTLY;

public class LabeledTextControl : TemplatedControl, ILabeledControl
{

    /// <summary>
    /// Key StyledProperty definition
    /// </summary>
    public static readonly StyledProperty<string> KeyProperty =
        AvaloniaProperty.Register<LabeledTextControl, string>(nameof(Key));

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
        AvaloniaProperty.Register<LabeledTextControl, string>(nameof(Label));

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
    /// Value StyledProperty definition
    /// </summary>
    public static readonly StyledProperty<string> ValueProperty =
        AvaloniaProperty.Register<LabeledTextControl, string>(nameof(Value));

    /// <summary>
    /// Gets or sets the Value property. This StyledProperty
    /// indicates ....
    /// </summary>
    public string Value
    {
        get => this.GetValue(ValueProperty);
        set => SetValue(ValueProperty, value);
    }

    /// <summary>
    /// LabelColumnWidth StyledProperty definition
    /// </summary>
    public static readonly StyledProperty<double> LabelColumnWidthProperty =
        AvaloniaProperty.Register<LabeledTextControl, double>(nameof(LabelColumnWidth), 150);

    /// <summary>
    /// Gets or sets the Width property. This StyledProperty
    /// indicates ....
    /// </summary>
    public double LabelColumnWidth
    {
        get => this.GetValue(LabelColumnWidthProperty);
        set => SetValue(LabelColumnWidthProperty, value);
    }
}