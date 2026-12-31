#!/bin/bash
# Published applications, one after the other on the same settings: are the shortcuts of the first kept?
D=com.partiscan.PartiScan
A=arm64; [ "$(uname -m)" = x86_64 ] && A=intel
state() { defaults export $D - > "$1.plist"; python - "$1.plist" <<'P'
import json, plistlib, sys
d = plistlib.load(open(sys.argv[1], "rb"))
exp = json.load(open("/tmp/up.json"))
k = d.get("keymap")
m = json.loads(k)["mapping"] if k else {}
print(sys.argv[1], "| keymap:", "present" if k else "ABSENT", sum(m.get(a) == v for a, v in exp.items()), "/", len(exp),
      "| menu:", d.get("menu_shortcuts"), "| palettes:", d.get("user_shortcuts"), "| keys:", len(d))
P
}
defaults write $D menu_shortcuts -string '{"menu:Notes/Petites notes de réplique": "Ctrl+Alt+F5"}'
defaults write $D user_shortcuts -string '{"button:tie": "Ctrl+Alt+F6"}'
state 0_before
for v in 0.52.0 1.0.0; do
  gh release download "v$v" -R "$GITHUB_REPOSITORY" -p "*macos-$A.dmg" -D "dmg$v"
  hdiutil attach -nobrowse -readonly -mountpoint "/tmp/m$v" dmg$v/*.dmg > /dev/null
  rm -rf "/Applications/PartiScan.app"; cp -R "/tmp/m$v/PartiScan.app" /Applications/
  /Applications/PartiScan.app/Contents/MacOS/PartiScan > "gui$v.log" 2>&1 &
  p=$!; sleep 60; screencapture -x "screen$v.png" || true
  osascript -e 'tell application "PartiScan" to quit' || true
  for i in $(seq 20); do kill -0 $p 2>/dev/null || break; sleep 1; done
  kill -0 $p 2>/dev/null && { echo "$v still open: terminated"; kill $p; sleep 2; } || echo "$v closed normally"
  tail -5 "gui$v.log"; state "after_$v"
done
ls -la ~/Library/Preferences | grep -i partiscan
