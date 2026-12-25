#!/bin/bash
# Double-clique sur ce fichier pour lancer l'application.
cd "$(dirname "$0")" || exit 1

convient() {
  "$1" -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1
}

trouver_python() {
  local dossier chemin
  for dossier in /opt/homebrew/bin /usr/local/bin /Library/Frameworks/Python.framework/Versions/Current/bin; do
    if [ -x "$dossier/python3" ] && convient "$dossier/python3"; then
      echo "$dossier/python3"
      return 0
    fi
  done
  chemin="$(command -v python3)" || return 1
  # Sans les outils Apple, /usr/bin/python3 ne fait qu'ouvrir une fenêtre d'installation.
  if [ "$chemin" = /usr/bin/python3 ] && [ "$(uname)" = Darwin ] && ! xcode-select -p >/dev/null 2>&1; then
    return 1
  fi
  convient "$chemin" && echo "$chemin"
}

if ! PYTHON="$(trouver_python)"; then
  echo "Il manque Python 3.9 ou plus récent."
  echo "Installe-le depuis https://www.python.org/downloads/ puis double-clique à nouveau sur ce fichier."
  [ "$(uname)" = Darwin ] && open "https://www.python.org/downloads/"
  read -r -p "Appuie sur Entrée pour fermer. "
  exit 1
fi

echo "Garde cette fenêtre ouverte pendant que tu utilises l'application."
if ! "$PYTHON" lancer.py; then
  echo
  echo "L'application s'est arrêtée sur une erreur. Copie le message ci-dessus pour obtenir de l'aide."
  read -r -p "Appuie sur Entrée pour fermer. "
  exit 1
fi
