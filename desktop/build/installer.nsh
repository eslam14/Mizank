; Close a running Mizanik automatically so the new version installs over the old one.
!macro customCheckAppRunning
  nsExec::Exec 'taskkill /F /IM "${APP_EXECUTABLE_FILENAME}" /T'
  Sleep 1500
!macroend
