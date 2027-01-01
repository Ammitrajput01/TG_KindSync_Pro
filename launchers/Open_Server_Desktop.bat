@echo off
title Kind Doctor — Oracle Server Desktop (1-Click noVNC)
cd /d c:\TG_KindSync_Pro
echo [1/3] Starting Oracle VPS Server Desktop & Firefox...
ssh -i oracle_key_latest.key -o StrictHostKeyChecking=no ubuntu@130.210.1.32 "sudo systemctl start tg-server-browser"
echo [2/3] Opening encrypted SSH tunnel on localhost:6080...
start "KindDoctor_VPS_Tunnel" /min ssh -i oracle_key_latest.key -o StrictHostKeyChecking=no -N -L 6080:127.0.0.1:6080 ubuntu@130.210.1.32
timeout /t 3 /nobreak >nul
echo [3/3] Opening Server Desktop in browser...
start "" "http://localhost:6080/vnc.html?autoconnect=true&resize=scale"
echo Done! Keep the minimized tunnel window open while using Server Desktop.
pause

