use AppleScript version "2.4"
use scripting additions

on padNumber(n, digits)
	set t to n as text
	repeat while (count t) < digits
		set t to "0" & t
	end repeat
	return t
end padNumber

on dateStamp(d)
	return (year of d as text) & "-" & my padNumber(month of d as integer, 2) & "-" & my padNumber(day of d, 2) & "T" & my padNumber(hours of d, 2) & "-" & my padNumber(minutes of d, 2) & "-" & my padNumber(seconds of d, 2)
end dateStamp

on showError(msg, num)
	if num is -128 then return
	try
		«event sysodisA» "Screenshot Sheets" given «class mesS»:msg, «class as A»:«constant EAlTwarN», «class givu»:90
	on error
		«event sysonotf» msg given «class appr»:"Screenshot Sheets"
	end try
end showError

on clearProgress()
	set progress total steps to 0
	set progress completed steps to 0
	set progress description to ""
	set progress additional description to ""
end clearProgress

on pythonCommand()
	set appBundle to «event earsffdr» me
	set resourceDir to POSIX path of («event sysorpth» "sheets.py" given «class in B»:appBundle)
	set runtimeFile to POSIX path of («event sysorpth» "python-path.txt" given «class in B»:appBundle)
	set pythonPath to «event sysoexec» "/bin/cat " & quoted form of runtimeFile
	return quoted form of pythonPath & " -B " & quoted form of resourceDir
end pythonCommand

on confirmExport()
	set selectedButton to «class bhit» of («event sysodlog» "Generate PDFs using your saved print settings." given «class btns»:{"Cancel", "Print Settings…", "Generate PDFs"}, «class dflt»:"Generate PDFs", «class canb»:"Cancel", «class appr»:"Screenshot Sheets")
	if selectedButton is "Print Settings…" then
		«event sysoexec» (my pythonCommand() & " --edit-settings")
		return false
	end if
	return true
end confirmExport

on renderSheets(inputArgs, isPhotos)
	set cmd to my pythonCommand()
	if isPhotos then set cmd to cmd & " --photos-batch"
	return «event sysoexec» cmd & " -- " & inputArgs
end renderSheets

on showResult(resultText, batchNote)
	set outputFolder to last paragraph of resultText
	set infoText to first paragraph of resultText
	if batchNote is not "" then set infoText to infoText & return & return & batchNote
	set answer to «event sysodlog» infoText given «class btns»:{"Done", "Show Folder", "Open PDFs"}, «class dflt»:"Open PDFs", «class appr»:"Screenshot Sheets", «class givu»:90
	if «class gavu» of answer then return
	if «class bhit» of answer is "Open PDFs" then
		«event sysoexec» "/usr/bin/open -a Preview " & quoted form of outputFolder & "/" & "*.pdf" & " >/dev/null"
	else if «class bhit» of answer is "Show Folder" then
		«event sysoexec» "/usr/bin/open " & quoted form of outputFolder
	end if
end showResult

on run
	set stage to missing value
	set completedCount to 0
	set skippedCount to 0
	set batchNote to ""
	try
		if not my confirmExport() then return
		set progress description to "Reading the selection in Photos"
		try
			with timeout of 45 seconds
				tell application "Photos.app" to set chosenItems to «class selc»
			end timeout
		on error msg number n
			if n is -1712 then error "Photos did not respond when Screenshot Sheets read the selection. Bring Photos to the foreground, then try again." number n
			error msg number n
		end try
		set itemCount to count chosenItems
		if itemCount = 0 then error "Select screenshots in Photos and open Screenshot Sheets again. You can also drop images, a folder, or a ZIP from Finder onto the app."
		set progress completed steps to 0
		set progress total steps to itemCount
		set progress description to "Exporting screenshots from Photos"
		set picturePath to POSIX path of («event earsffdr» «constant afdrpdoc»)
		set stage to «event sysoexec» "/usr/bin/mktemp -d " & quoted form of (picturePath & ".screenshot-sheets.XXXXXXXX")
		set completedDir to stage & "/completed"
		«event sysoexec» "/bin/mkdir " & quoted form of completedDir
		set counter to 0
		repeat with photoRef in chosenItems
			set counter to counter + 1
			set progress additional description to "Exporting item " & counter & " of " & itemCount
			set itemPrefix to my padNumber(counter, 6)
			set pendingDir to stage & "/" & itemPrefix
			«event sysoexec» "/bin/mkdir " & quoted form of pendingDir
			set targetFolder to POSIX file pendingDir as alias
			set exported to false
			try
				set sourceItem to contents of photoRef
				with timeout of 180 seconds
					tell application "Photos.app"
						set captureDate to date of sourceItem
						«event IPXSexpo» {sourceItem} with «class usMA» given «class insh»:targetFolder
					end tell
				end timeout
				set exported to true
			on error msg number n
				if n is -128 then error msg number n
				if n is -10000 or n is -1728 then
					set skippedCount to skippedCount + 1
				else
					set remainingCount to itemCount - counter + 1
					if n is -1712 then set msg to "Photos stopped responding."
					set batchNote to msg & " Export stopped at item " & counter & " of " & itemCount & ". " & remainingCount & " item(s) still need to be exported."
					exit repeat
				end if
			end try
			if exported then
				set stamp to ""
				if captureDate is not missing value then set stamp to my dateStamp(captureDate)
				set itemDir to completedDir & "/" & itemPrefix & "-" & stamp
				«event sysoexec» "/bin/mv " & quoted form of pendingDir & " " & quoted form of itemDir
				set completedCount to completedCount + 1
			end if
			set progress completed steps to counter
		end repeat
		if skippedCount > 0 then
			if batchNote is not "" then set batchNote to batchNote & space
			set batchNote to batchNote & "Photos could not export " & skippedCount & " item(s)."
		end if
		if completedCount = 0 then
			if batchNote is "" then set batchNote to "Photos did not export any screenshots from this selection."
			error batchNote
		end if
		set progress description to "Creating PDF sheets"
		set progress additional description to "Saving the batch in iCloud Drive → Screenshot Sheets"
		set resultText to my renderSheets(quoted form of completedDir, true)
	on error msg number n
		my clearProgress()
		if completedCount > 0 then
			set msg to msg & return & return & "Exported files are available in " & completedDir
		else if stage is not missing value then
			«event sysoexec» "/bin/rm -rf " & quoted form of stage
		end if
		my showError(msg, n)
		return
	end try
	my clearProgress()
	«event sysoexec» "/bin/rm -rf " & quoted form of stage
	try
		my showResult(resultText, batchNote)
	on error msg number n
		my showError("The PDFs were saved in iCloud Drive → Screenshot Sheets. " & msg, n)
	end try
end run

on open droppedItems
	try
		if not my confirmExport() then return
		set inputArgs to ""
		repeat with anItem in droppedItems
			set inputArgs to inputArgs & " " & quoted form of (POSIX path of anItem)
		end repeat
		set resultText to my renderSheets(inputArgs, false)
		my showResult(resultText, "")
	on error msg number n
		my showError(msg, n)
	end try
end open

