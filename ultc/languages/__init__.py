"""Front ends: Python, JavaScript, C# and Rust, translated into the tree of the core language."""
import importlib
import os

from .. import syntax

EXTENSIONS = {'.ult': 'ult', '.py': 'python', '.js': 'javascript', '.mjs': 'javascript', '.cs': 'csharp', '.rs': 'rust'}


def language_of(path):
    """The language of a file by its extension; anything unknown is taken for the core language."""
    return EXTENSIONS.get(os.path.splitext(path)[1].lower(), 'ult')


def parse(text, language='ult'):
    """-> (declarations, errors)"""
    if language == 'ult':
        return syntax.parse(text)
    return importlib.import_module('.' + language, __name__).parse(text)
