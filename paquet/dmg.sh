#!/bin/bash
# Usage : paquet/dmg.sh <dossier contenant l'application> <fichier.dmg>
set -euo pipefail
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
cp -Rc "$1/Texte en voix.app" "$tmp/" 2>/dev/null || ditto "$1/Texte en voix.app" "$tmp/Texte en voix.app"
ln -s /Applications "$tmp/Applications"
hdiutil create -quiet -volname "Texte en voix" -srcfolder "$tmp" -ov -format UDZO "$2"
