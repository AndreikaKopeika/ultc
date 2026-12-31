#!/usr/bin/env python3
"""Run the compiler from a checkout: python ultc.py file.ult"""
import sys

from ultc.cli import main

if __name__ == '__main__':
    sys.exit(main())
