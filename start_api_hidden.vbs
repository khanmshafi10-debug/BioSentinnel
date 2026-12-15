' Starts sentinel_service.bat (the API) and sentinel_tunnel.bat (public address for the app)
' without console windows. Used at Windows sign-in (Startup folder entry and the
' "BioSentinel AI server" scheduled task). Safe to run more than once: a part that is
' already running is not started again.
Set fso = CreateObject("Scripting.FileSystemObject")
here = fso.GetParentFolderName(WScript.ScriptFullName)
Set sh = CreateObject("WScript.Shell")

Function IsRunning(script)
  Set wmi = GetObject("winmgmts:\\.\root\cimv2")
  Set found = wmi.ExecQuery("SELECT ProcessId FROM Win32_Process WHERE Name = 'cmd.exe' AND CommandLine LIKE '%" & script & "%'")
  IsRunning = (found.Count > 0)
End Function

If Not IsRunning("sentinel_service.bat") Then
  sh.Run """" & here & "\sentinel_service.bat""", 0, False
End If
If fso.FileExists(here & "\tools\bin\cloudflared.exe") And Not IsRunning("sentinel_tunnel.bat") Then
  sh.Run """" & here & "\sentinel_tunnel.bat""", 0, False
End If
