namespace EXACTLY
{
    public interface ILabeledControl
    {
        string Key { get; set; }
        string Label { get; set; }
        double LabelColumnWidth { get; set; }
    }
}