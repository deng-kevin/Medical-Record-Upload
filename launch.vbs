Dim objShell, objFSO, strDir
Set objShell = CreateObject("WScript.Shell")
Set objFSO   = CreateObject("Scripting.FileSystemObject")
strDir = objFSO.GetParentFolderName(WScript.ScriptFullName) & "\app"
objShell.Run "pythonw """ & strDir & "\medical_records_uploader.py""", 0, False