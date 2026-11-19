#!/bin/bash
# macOS: duplo clique para abrir a interface do calendário de exames.
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  echo "A preparar o Python pela primeira vez (só acontece uma vez)..."
  python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt || { echo "Falhou. Está o Python 3 instalado?"; read -r; exit 1; }
fi
.venv/bin/python interface.py
