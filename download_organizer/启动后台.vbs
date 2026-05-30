Set ws = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
' Get the directory where this script lives (not the current working directory)
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
mainPy = scriptDir & "\main.py"

' Launch pythonw.exe (no console) with --tray flag
ws.Run "pythonw.exe """ & mainPy & """ --tray", 0, False
