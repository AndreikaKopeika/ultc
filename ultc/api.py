"""What the shipped game can bind: types, methods, fields and enums from api.json.gz.

The file is generated from the game's own assemblies by tools/dump_api, so a method that is
listed here exists in the build and a method that is missing was stripped from it.
"""
import difflib
import gzip
import json
import os

FLOAT, INT, BOOL, STRING, VOID = 'float', 'int', 'bool', 'string', 'void'
VEC2, VEC3, QUAT, COLOR = 'vec2', 'vec3', 'quat', 'color'
ANY = 'object'                              # System.Object: a value whose type is not known

CLR = {
    FLOAT: 'System.Single', INT: 'System.Int32', BOOL: 'System.Boolean', STRING: 'System.String',
    VOID: 'System.Void', VEC2: 'UnityEngine.Vector2', VEC3: 'UnityEngine.Vector3',
    QUAT: 'UnityEngine.Quaternion', COLOR: 'UnityEngine.Color', ANY: 'System.Object',
}
SHORT = {v: k for k, v in CLR.items()}
VALUE_TYPES = frozenset((FLOAT, INT, BOOL, VEC2, VEC3, QUAT, COLOR))

UOBJECT = 'UnityEngine.Object'
GAMEOBJECT = 'UnityEngine.GameObject'
TRANSFORM = 'UnityEngine.Transform'
COMPONENT = 'UnityEngine.Component'
BEHAVIOUR = 'UnityEngine.MonoBehaviour'
TYPE = 'System.Type'

ALIASES = {'obj': UOBJECT, 'tf': TRANSFORM, 'str': STRING}

_SYSTEM = ', Version=4.0.0.0, Culture=neutral, PublicKeyToken=b77a5c561934e089'
ASSEMBLIES = {
    'mscorlib': 'mscorlib' + _SYSTEM, 'System': 'System' + _SYSTEM,
    'System.Core': 'System.Core, Version=4.0.0.0, Culture=neutral, PublicKeyToken=7cec85d7bea7798e',
    'Newtonsoft.Json': 'Newtonsoft.Json, Version=13.0.0.0, Culture=neutral, PublicKeyToken=30ad4fe6b2a6aeed',
}

# Internal types that calls on runtime objects go through.
INTERNAL = {'System.ComponentModel.MemberDescriptor': 'System', 'System.SecurityUtils': 'System',
            'System.Linq.Expressions.Interpreter.CallInstruction': 'System.Core'}

# UltEvents returns null without calling anything whose declaring type matches these.
BLOCKED_TYPES = frozenset(('UnityEngine.Application', 'UnityEngine.Device.Application', 'UnityEngine.Microphone',
                           'UnityEngine.WebCamTexture', 'UnityEngine.WWW'))
BLOCKED_NAMESPACES = ('oculus', 'steamworks', 'system.diagnostics', 'system.io', 'system.net', 'system.runtime',
                      'system.security', 'system.xml', 'unityengine.networking', 'unityengine.windows',
                      'websocketsharp')

# Components that come from a mod rather than from the game.
_RPC = 'LabFusion.Marrow.Integration.'
MOD_TYPES = {
    _RPC + 'RPCBool': {'GetLatestValue': ['bool'], 'SetValue': ['bool|bool']},
    _RPC + 'RPCFloat': {'GetLatestValue': ['float'], 'SetValue': ['bool|float']},
    _RPC + 'RPCInt': {'GetLatestValue': ['int'], 'SetValue': ['bool|int']},
    _RPC + 'RPCString': {'GetLatestValue': ['string'], 'SetValue': ['bool|string']},
    _RPC + 'RPCVector3': {'GetLatestValue': ['vec3'], 'SetValue': ['bool|vec3']},
    _RPC + 'RPCEvent': {'Invoke': ['bool']},
    _RPC + 'OwnershipEvents': {'IsOwner': ['bool'], 'TakeOwnership': ['void'], 'GetOwner': ['int']},
    _RPC + 'ServerEvents': {'IsHost': ['bool'], 'HasServer': ['bool'], 'GetServerName': ['string'],
                            'GetPlayerCount': ['int']},
}


def blocked(clr):
    name = clr.replace('[]', '').split('+')[0]
    space = name.rpartition('.')[0].lower()
    return name in BLOCKED_TYPES or any(b in space for b in BLOCKED_NAMESPACES)


class Overload:
    __slots__ = ('owner', 'name', 'static', 'ret', 'params')

    def __init__(self, owner, name, static, sig):
        parts = [SHORT.get(p, p) for p in sig.split('|')]
        self.owner, self.name, self.static, self.ret, self.params = owner, name, static, parts[0], parts[1:]

    def __str__(self):
        return '%s(%s)' % (self.name, ', '.join(display(p) for p in self.params))


def display(ty):
    """A type the way it is written in source."""
    return ty.rpartition('.')[2].replace('+', '.') if '.' in ty else ty


class Api:
    def __init__(self, path=None):
        path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'api.json.gz')
        with gzip.open(path, 'rt', encoding='utf-8') as f:
            self.types = json.load(f)
        for name, methods in MOD_TYPES.items():
            self.types.setdefault(name, {'asm': 'LabFusion', 'base': BEHAVIOUR, 'methods': methods, 'mod': True})
        self.by_short = {}
        for name in self.types:
            self.by_short.setdefault(name.rpartition('.')[2], []).append(name)

    # -- types

    def find(self, name):
        """Source spelling -> type, or None. Raises ValueError when a short name is ambiguous."""
        if name.endswith('[]'):
            item = self.find(name[:-2])
            return item and item + '[]'
        name = ALIASES.get(name, name)
        if name in CLR:
            return name
        full = CLR.get(name, name)
        if full in SHORT:
            return SHORT[full]
        if name in self.types:
            return name
        nested = name.replace('.', '+')
        found = self.by_short.get(name) or self.by_short.get(nested) or []
        if '.' in name and not found:
            head, _, tail = name.rpartition('.')
            if head in self.types and head + '+' + tail in self.types:
                return head + '+' + tail
        if len(found) > 1:
            for space in ('UnityEngine.', 'System.', 'TMPro.', 'SLZ.Marrow.'):
                near = [f for f in found if f.startswith(space)]
                if near:
                    found = near[:1] if len(near) == 1 or space == 'UnityEngine.' else near
                    break
        if len(found) > 1:
            raise ValueError('%r could be %s; write the full name' % (name, ' or '.join(sorted(found)[:4])))
        return SHORT.get(found[0], found[0]) if found else None

    def info(self, ty):
        return self.types.get(CLR.get(ty, ty))

    def known(self, ty):
        return self.info(ty) is not None

    def aqn(self, ty):
        """Assembly-qualified name, or None for a type the catalogue does not have."""
        if ty.endswith('[]'):
            item = self.aqn(ty[:-2])
            return item and item.replace(', ', '[], ', 1)
        clr = CLR.get(ty, ty)
        info = self.types.get(clr)
        asm = info['asm'] if info else INTERNAL.get(clr) or ('mscorlib' if clr.startswith('System.') else None)
        if asm is None:
            return None
        return '%s, %s' % (clr, ASSEMBLIES.get(asm, asm + ', Version=0.0.0.0, Culture=neutral, PublicKeyToken=null'))

    def bases(self, ty):
        """The type and everything it derives from."""
        if ty.endswith('[]'):
            return [ty, 'System.Array', ANY]
        out, clr = [], CLR.get(ty, ty)
        while clr in self.types and len(out) < 32:
            out.append(SHORT.get(clr, clr))
            clr = self.types[clr].get('base', '')
        return out or [ty]

    def derives(self, ty, base):
        return base == ANY or base in self.bases(ty)

    def enum(self, ty):
        info = self.info(ty)
        return info.get('enum') if info else None

    # -- members

    def overloads(self, ty, name, static=False):
        out = []
        for owner in self.bases(ty):
            info = self.info(owner)
            if info:
                sigs = info.get('statics' if static else 'methods', {}).get(name, ())
                seen = {tuple(o.params) for o in out}
                out += [o for o in (Overload(owner, name, static, s) for s in sigs) if tuple(o.params) not in seen]
        return out

    def field(self, ty, name):
        """-> (declaring type, field type) or None"""
        for owner in self.bases(ty):
            info = self.info(owner)
            f = info and info.get('fields', {}).get(name)
            if f:
                return owner, SHORT.get(f, f)
        return None

    def unbindable(self, ty, name):
        return any(name in (self.info(o) or {}).get('unbindable', ()) for o in self.bases(ty))

    def members(self, ty, static=False):
        """Names as they are written in source: properties without get_/set_."""
        names = set()
        for owner in self.bases(ty):
            info = self.info(owner) or {}
            for m in info.get('statics' if static else 'methods', ()):
                names.add(m[4:] if m[:4] in ('get_', 'set_') else m)
            names.update(info.get('fields', ()) if not static else ())
        return names

    def suggest(self, ty, name, static=False):
        near = difflib.get_close_matches(name, sorted(self.members(ty, static)), 1, 0.6)
        return '; did you mean %r?' % near[0] if near else ''

    def event_params(self, component, field):
        """Parameter types an UltEvent field passes on, or None if that is not known."""
        found = self.field(component, field)
        if not found:
            return None
        for t in self.bases(found[1]):
            base = (self.info(t) or {}).get('base', '')
            if base.startswith('UltEvents.UltEvent`'):
                return [SHORT.get(p, p) for p in base[base.index('<') + 1:-1].split(',')]
            if t == 'UltEvents.UltEvent' or base in ('UltEvents.UltEvent', 'UltEvents.UltEventBase'):
                return []
        return None


_shared = None


def load():
    global _shared
    if _shared is None:
        _shared = Api()
    return _shared
