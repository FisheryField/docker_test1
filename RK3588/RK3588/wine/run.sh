#!/bin/sh
set -eu
export HOME=/tmp WINEPREFIX=/tmp/p WINEDEBUG=-all DOTNET_EnableDiagnostics=0 BOX64_LOG=1
export BOX64_LD_LIBRARY_PATH=/usr/lib/x86_64-linux-gnu:/usr/lib/wine
export WINELOADERNOEXEC=1 WINEPRELOADRESERVE=0-0 WINELOADER=/usr/lib/wine/wine64
uname -m
box64 -v
tar --no-same-owner -xf /prefix.tar -C /tmp
exec timeout -k 5 360 box64 /usr/lib/wine/wine64 'Z:\runtime\dotnet.exe' 'Z:\app\KossiNet10.dll'
