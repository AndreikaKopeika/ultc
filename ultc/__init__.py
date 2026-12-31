"""ultc: a small language that compiles to UltEvents call lists."""
from .compiler import VERSION, Compiler
from .syntax import UltError

__version__ = VERSION
__all__ = ['Compiler', 'UltError', 'VERSION', 'main']


def main(argv=None):
    from .cli import main as run
    return run(argv)
