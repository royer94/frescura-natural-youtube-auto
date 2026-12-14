Set WshShell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
pythonExe = baseDir & "\.venv\Scripts\pythonw.exe"
If Not fso.FileExists(pythonExe) Then
    pythonExe = baseDir & "\.venv\Scripts\python.exe"
End If

' Inicia el servidor local en segundo plano (sin ventana negra)
WshShell.CurrentDirectory = baseDir
WshShell.Run """" & pythonExe & """ -m uvicorn web_app:app --host 0.0.0.0 --port 8765", 0, False

WScript.Sleep 1800

' Intenta abrir como app de escritorio independiente en Edge o Chrome
edgePath = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
chromePath = "C:\Program Files\Google\Chrome\Application\chrome.exe"

If fso.FileExists(chromePath) Then
    WshShell.Run """" & chromePath & """ --app=http://localhost:8765", 1, False
ElseIf fso.FileExists(edgePath) Then
    WshShell.Run """" & edgePath & """ --app=http://localhost:8765", 1, False
Else
    WshShell.Run "http://localhost:8765", 1, False
End If
