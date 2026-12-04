Set WshShell = CreateObject("WScript.Shell")
Set FSO = CreateObject("Scripting.FileSystemObject")
ScriptDir = FSO.GetParentFolderName(WScript.ScriptFullName)
PythonW = ScriptDir & "\server\.venv\Scripts\pythonw.exe"
AppScript = ScriptDir & "\server\pc_app.py"
WshShell.Run """" & PythonW & """ """ & AppScript & """", 0, False
