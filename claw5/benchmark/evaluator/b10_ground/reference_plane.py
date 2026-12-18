"""Compatibility import for the original experiments."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'scripts'))
from pcb_plane import distances, wave, visual
