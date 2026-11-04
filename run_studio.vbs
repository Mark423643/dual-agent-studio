Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = "C:\Users\user\Desktop\Project Claude code\Claude with gemini agents"
WshShell.Run "pythonw.exe app.py", 0, False
