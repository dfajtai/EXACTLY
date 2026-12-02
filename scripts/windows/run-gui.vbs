' Start EXACTLY from source with no window at all besides the program's own:
' double-click this file (needs scripts\windows\install.bat to have been run).
' Extra arguments are passed on: a workbook, --project FILE.
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
root = fso.GetParentFolderName(fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName)))
python = root & "\.venv\Scripts\pythonw.exe"
If Not fso.FileExists(python) Then
    MsgBox "Virtual environment not found. Run scripts\windows\install.bat first.", 16, "EXACTLY"
    WScript.Quit 1
End If
args = ""
For Each a In WScript.Arguments
    args = args & " """ & a & """"
Next
shell.CurrentDirectory = root
shell.Run """" & python & """ -m exactly.gui_entry" & args, 0, False
