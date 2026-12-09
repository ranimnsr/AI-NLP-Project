"""Chemins du projet (un seul endroit au lieu de Path(__file__).parents[n] partout)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
