Option Explicit
Dim files, shell, script
Set files = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
script = files.BuildPath(files.GetParentFolderName(WScript.ScriptFullName), "Benchmark.ps1")
shell.Run "powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & script & """", 0, False
