#Requires AutoHotkey v2.0
#MaxThreadsPerHotkey 5
#Include "C:\Users\Danis\sber-lamp\debug_log.ahk"

; Горячие клавиши:
;   F10          — переключение лампы (вкл/выкл)
;   Alt+1..9     — яркость 10%..90%
;   Alt+0        — яркость 100%

Log(msg) {
    FileAppend FormatTime(, "HH:mm:ss") " " msg "`n", "C:\Users\Danis\sber-lamp\hotkey.log"
}

Log("script started")

RunLamp(args) {
    RunWait('python -X utf8 "C:\Users\Danis\sber-lamp\lamp.py" ' args, 'C:\Users\Danis\sber-lamp', 'Hide')
}

F10::
{
    Log("F10 pressed")
    RunLamp("toggle")
    Log("F10 done")
}
return

!1::
{
    Log("Alt+1 pressed")
    RunLamp("brightness 10")
    Log("Alt+1 done")
}
return

!2::
{
    Log("Alt+2 pressed")
    RunLamp("brightness 20")
    Log("Alt+2 done")
}
return

!3::
{
    Log("Alt+3 pressed")
    RunLamp("brightness 30")
    Log("Alt+3 done")
}
return

!4::
{
    Log("Alt+4 pressed")
    RunLamp("brightness 40")
    Log("Alt+4 done")
}
return

!5::
{
    Log("Alt+5 pressed")
    RunLamp("brightness 50")
    Log("Alt+5 done")
}
return

!6::
{
    Log("Alt+6 pressed")
    RunLamp("brightness 60")
    Log("Alt+6 done")
}
return

!7::
{
    Log("Alt+7 pressed")
    RunLamp("brightness 70")
    Log("Alt+7 done")
}
return

!8::
{
    Log("Alt+8 pressed")
    RunLamp("brightness 80")
    Log("Alt+8 done")
}
return

!9::
{
    Log("Alt+9 pressed")
    RunLamp("brightness 90")
    Log("Alt+9 done")
}
return

!0::
{
    Log("Alt+0 pressed")
    RunLamp("brightness 100")
    Log("Alt+0 done")
}
return
