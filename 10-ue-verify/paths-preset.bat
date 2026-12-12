@echo off
rem Preset paths for the known machine. Only applied when the path actually exists.
rem UE 5.5 engine (path confirmed in the 2026-12-09 Windows report)
if exist "D:\unreal engine\Epic Games\UE_5.5\Engine\Binaries\Win64\UnrealEditor-Cmd.exe" (
    set "UE_ENGINE_ROOT=D:\unreal engine\Epic Games\UE_5.5"
)
rem Alternative install root (same engine, in case only this one exists)
if exist "D:\unreal engine\UE_5.5\Engine\Binaries\Win64\UnrealEditor-Cmd.exe" (
    set "UE_ENGINE_ROOT=D:\unreal engine\UE_5.5"
)
if exist "C:\Program Files\Epic Games\UE_5.5\Engine\Binaries\Win64\UnrealEditor-Cmd.exe" (
    if not defined UE_ENGINE_ROOT set "UE_ENGINE_ROOT=C:\Program Files\Epic Games\UE_5.5"
)
exit /b 0
