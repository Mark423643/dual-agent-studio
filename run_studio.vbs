Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = "C:\Users\user\Desktop\Project Claude code\Claude with gemini agents"
WshShell.Run Chr(34) & "C:\Users\user\Desktop\Project Claude code\Claude with gemini agents\.venv\Scripts\pythonw.exe" & Chr(34) & " app.py", 0, False
