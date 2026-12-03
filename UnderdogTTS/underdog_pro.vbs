Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

dir = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = dir

pyw = dir & "\.venv\Scripts\pythonw.exe"
depsOk = dir & "\.venv\.deps_ok"
modelOk = dir & "\underdog-woof\.model_ok"

If fso.FileExists(pyw) And fso.FileExists(depsOk) And fso.FileExists(modelOk) Then
    ' setup finished before: straight to the GUI, no console window
    sh.Run """" & pyw & """ """ & dir & "\underdog_studio_pro.py""", 0, False
Else
    ' first run (or something got deleted): run the setup bat, it launches the GUI at the end
    sh.Run """" & dir & "\underdog_pro.bat""", 1, False
End If
