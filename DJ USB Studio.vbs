' DJ USB Studio — Windows 10/11 Silent Single-Entry Launcher (no console black window)
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = scriptDir

venvPy = scriptDir & "\.venv\Scripts\pythonw.exe"
If fso.FileExists(venvPy) Then
    pyExe = """" & venvPy & """"
Else
    pyExe = "pythonw.exe"
End If

shell.Run pyExe & " """ & scriptDir & "\launch.py""", 0, False
