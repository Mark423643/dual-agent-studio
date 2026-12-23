Set WshShell = CreateObject("WScript.Shell")
Set Fso = CreateObject("Scripting.FileSystemObject")
BaseDir = Fso.GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = BaseDir
PythonPath = BaseDir & "\.venv\Scripts\pythonw.exe"
If Not Fso.FileExists(PythonPath) Then PythonPath = "pythonw"
AppPath = BaseDir & "\app.py"
WshShell.Run Chr(34) & PythonPath & Chr(34) & " " & Chr(34) & AppPath & Chr(34), 0, False
