' Inicia o PC Monitor sem janela (porta 8090).
Set sh = CreateObject("WScript.Shell")
dir = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = dir
args = """" & dir & "\server.py"" --port 8090"

' Tenta pythonw (Python no PATH); se não houver, usa o lançador "pyw" do Python para Windows.
On Error Resume Next
sh.Run "pythonw " & args, 0, False
If Err.Number <> 0 Then
  Err.Clear
  sh.Run "pyw " & args, 0, False
  If Err.Number <> 0 Then
    MsgBox "Python não encontrado. Instale o Python 3 (python.org) marcando ""Add python.exe to PATH"".", 16, "PC Monitor"
  End If
End If
