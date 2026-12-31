#!/usr/bin/env python3
"""Run a compiled program without Unity: python ultsim.py file.ult --steps 10"""
import sys

from ultc.cli import simulate

if __name__ == '__main__':
    sys.exit(simulate())
