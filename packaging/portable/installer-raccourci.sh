#!/bin/sh
# Ajoute PartiScan au menu des applications (utilisateur courant, sans droits administrateur).
# Adds PartiScan to the applications menu (current user, no admin rights).
D="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/partiscan.desktop" <<EOD
[Desktop Entry]
Type=Application
Name=PartiScan
Comment=Reconnaissance optique de partitions / Optical music recognition
Exec="$D/PartiScan" %F
Icon=$D/_internal/partiscan/gui/icon.png
Terminal=false
Categories=AudioVideo;Audio;Music;
MimeType=application/pdf;
EOD
chmod +x "$D/PartiScan"
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
echo "PartiScan ajouté au menu / added to the menu."
