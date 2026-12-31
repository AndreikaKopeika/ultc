"""Files that let an editor complete and check scripts: ult.pyi, ult.d.ts, Ult.cs and a Rust crate.

They describe what the game has and are never run; the compiler reads only the script.
"""
import glob
import keyword
import os
import re

from . import api as api_module
from . import builtins
from .api import ANY, BOOL, CLR, COLOR, FLOAT, INT, QUAT, SHORT, STRING, TYPE, UOBJECT, VEC2, VEC3, VOID
from .compiler import EVENTS

SPACES = ('UnityEngine', 'TMPro', 'UltEvents', 'SLZ', 'LabFusion')
LEFT_OUT = ('UnityEngine.Experimental', 'UnityEngineInternal', '.MLAgents', '.XR.', '.Profiling', 'LowLevel', 'Obsolete')
STATIC_CLASSES = ('Time Physics Mathf Input Debug Random Quaternion Vector2 Vector3 Vector4 Color Resources RenderSettings '
                  'Screen LayerMask PlayerPrefs JsonUtility QualitySettings Graphics Shader').split()
NUMBER_LIKE = {'System.Double': FLOAT, 'System.Int64': INT, 'System.UInt32': INT, 'System.Int16': INT, 'System.UInt16': INT,
               'System.Byte': INT, 'System.UInt64': INT, 'System.Char': STRING}
VALUES = {VEC2: 'xy', VEC3: 'xyz', 'UnityEngine.Vector4': 'xyzw', COLOR: 'rgba'}
NOTE = 'Written by "ultc --types". Only editors read this file; it lists what BONELAB has.'
EVENT_HELP = ' '.join(EVENTS)


class Class:
    def __init__(self, ty, name):
        self.ty, self.name, self.base, self.enum = ty, name, None, None
        self.props = {}         # name -> (type, can be assigned, static)
        self.methods = {}       # name -> [Overload]


class Library:
    """The part of the catalogue that scripts work with: components, and every type they mention."""

    def __init__(self, api=None):
        self.api = api or api_module.load()
        self.names = {}         # type -> the way it is written
        names = [n for n in self.api.types if '+' not in n and self.wanted(n) and self.api.derives(n, UOBJECT)]
        todo = names + ['UnityEngine.' + n for n in STATIC_CLASSES]
        seen = set()
        while todo:
            ty = todo.pop()
            ty = SHORT.get(ty, ty)
            info = self.api.info(ty)
            if ty in seen or info is None or not self.wanted(ty):
                continue
            seen.add(ty)
            mentioned = [p for kind in ('methods', 'statics') for sigs in info.get(kind, {}).values() for s in sigs for p in s.split('|')]
            todo += [t.replace('[]', '') for t in mentioned + list(info.get('fields', {}).values()) + [info.get('base', '')]]
        for ty in sorted(seen, key=lambda t: CLR.get(t, t)):
            name = CLR.get(ty, ty).rpartition('.')[2]
            try:
                known = self.api.find(name.replace('+', '.')) == ty
            except ValueError:
                known = False
            if known and '+' not in name:
                self.names[ty] = name
        self.classes = self.ordered([self.read(ty) for ty in self.names])

    def wanted(self, ty):
        clr = CLR.get(ty, ty)
        return (clr.split('.')[0] in SPACES and '<' not in clr and '`' not in clr and not api_module.blocked(clr)
                and not any(s in clr for s in LEFT_OUT))

    def read(self, ty):
        info, out = self.api.info(ty), Class(ty, self.names[ty])
        if info.get('enum'):
            out.enum = [m for m in info['enum'] if re.fullmatch(r'\w+', m)]
            return out
        out.base = next((b for b in self.api.bases(ty)[1:] if b in self.names), None)
        for static in (True, False):
            for name, sigs in sorted(info.get('statics' if static else 'methods', {}).items()):
                if not re.fullmatch(r'\w+', name) or name.startswith('op_') or self.api.unbindable(ty, name):
                    continue
                found = [o for o in self.api.overloads(ty, name, static) if o.owner == ty]
                if name[:4] == 'get_' and [o for o in found if not o.params]:
                    writable = bool(self.api.overloads(ty, 'set_' + name[4:], static))
                    out.props[name[4:]] = found[0].ret, writable, static
                elif name[:4] == 'set_':
                    if len(found[0].params) == 1:
                        out.props.setdefault(name[4:], (found[0].params[0], True, static))
                elif name[:4] != 'get_':
                    out.methods.setdefault(name, []).extend(found)
        for name, field in sorted(info.get('fields', {}).items()):
            if re.fullmatch(r'[A-Za-z_]\w*', name):
                out.props.setdefault(name, (SHORT.get(field, field), True, False))
        for name in [n for n in out.props if 'k__BackingField' in n or n[:1] == '_' and n[1:] in out.props]:
            del out.props[name]
        for name, found in out.methods.items():
            if not all(o.static for o in found):        # one name cannot be both in every language
                out.methods[name] = [o for o in found if not o.static]
        for (owner, name), (value, _) in builtins.TYPE_CONSTS.items():
            if owner == CLR.get(ty, ty):
                out.props[name] = value, False, True
        return out

    def ordered(self, classes):
        """Base classes first."""
        by_type, out, done = {c.ty: c for c in classes}, [], set()

        def add(c):
            if c.ty not in done:
                done.add(c.ty)
                if c.base:
                    add(by_type[c.base])
                out.append(c)
        for c in classes:
            add(c)
        return out

    def simplify(self, ty):
        return NUMBER_LIKE.get(ty, ty)


def functions():
    """The built-in functions of the core language: name -> [(parameter types, result)]"""
    out = {name: [(sig, ret) for _, _, sig, ret in found] for name, found in builtins.FUNCS.items()}
    out.update({name: [((), VEC3 if name == 'gravity' else FLOAT)] for name in builtins.PROPERTIES})
    return out


def optional(ty, axis):
    """new Vector3(x, y) and new Color(r, g, b) are complete."""
    return (ty, axis) in ((VEC3, 'z'), (COLOR, 'a'))


def one_per(items, key):
    out = {}
    for i in items:
        out.setdefault(key(i), i)
    return list(out.values())


# -- Python

class PythonStubs:
    WORDS = {FLOAT: 'float', INT: 'int', BOOL: 'bool', STRING: 'str', VOID: 'None', VEC2: 'Vector2', VEC3: 'Vector3', QUAT: 'Quaternion',
             COLOR: 'Color', ANY: 'Any', TYPE: 'Any'}

    def __init__(self, library):
        self.lib = library

    def type(self, ty):
        ty = self.lib.simplify(ty)
        if ty.endswith('[]'):
            return 'Sequence[%s]' % self.type(ty[:-2])
        return self.WORDS.get(ty) or self.lib.names.get(ty) or 'Any'

    def text(self):
        out = ['"""%s"""' % NOTE, 'from typing import Any, Callable, ContextManager, Final, Literal, Sequence, TypeVar, overload', '',
               '_T = TypeVar("_T")', '_F = TypeVar("_F", bound=Callable[..., Any])',
               'EventKind = Literal[%s]' % ', '.join('"%s"' % e for e in EVENTS), '', '''
def prefab(path: str) -> None:
    """The prefab this script belongs to."""
@overload
def use(path: str) -> GameObject:
    """An object of the prefab, by its path from the root; "" is the root itself."""
@overload
def use(path: str, component: type[_T]) -> _T:
    """A component of an object of the prefab."""
def extern(type_name: str) -> Any:
    """A type that is not listed here, by its assembly-qualified name."""
def expose(value: _T) -> _T:
    """A constant that can be changed in Unity without touching the script."""
def const(value: _T) -> _T: ...
def on(target: Any, kind: EventKind | str) -> Callable[[_F], _F]:
    """Run the function on this event of the target."""
def when(condition: bool) -> ContextManager[None]:
    """with when(...): runs once each time the condition becomes true."""
def otherwise() -> ContextManager[None]:
    """After "with when(...)": runs once each time the condition becomes false."""
def after(seconds: float) -> ContextManager[None]:
    """with after(...): runs the block later; the script goes on at once."""
def cast(type: type[_T], value: Any) -> _T: ...
def typeof(type: type) -> Any: ...
def clamp(x: float, lowest: float, highest: float) -> float: ...''']
        for name, sigs in sorted(functions().items()):
            if name in ('abs', 'min', 'max', 'round', 'pow', 'clamp'):
                continue
            many = len(sigs) > 1
            for sig, ret in sigs:
                out += ['@overload'] * many
                out.append('def %s(%s) -> %s: ...' % (name, ', '.join('%s: %s' % (n, self.type(t)) for n, t in zip('abcd', sig)), self.type(ret)))
        for c in self.lib.classes:
            out += [''] + self.declaration(c)
        return '\n'.join(out) + '\n'

    def declaration(self, c):
        head = 'class %s(%s):' % (c.name, c.base and self.type(c.base) or 'object') if c.base else 'class %s:' % c.name
        if c.enum is not None:
            return [head] + (['    %s: %s' % (self.word(m), c.name) for m in c.enum] or ['    ...'])
        out = []
        if c.ty in VALUES:
            axes = VALUES[c.ty]
            out.append('def __init__(self, %s) -> None: ...' % ', '.join('%s: float%s' % (a, ' = ...' if optional(c.ty, a) else '') for a in axes))
            for op in ('add', 'sub'):
                out.append('def __%s__(self, other: %s) -> %s: ...' % (op, c.name, c.name))
            out += ['def __mul__(self, other: float%s) -> %s: ...' % (' | ' + c.name if c.ty == VEC2 else '', c.name),
                    'def __rmul__(self, other: float) -> %s: ...' % c.name, 'def __truediv__(self, other: float) -> %s: ...' % c.name,
                    'def __neg__(self) -> %s: ...' % c.name]
            c.props.update({a: (FLOAT, True, False) for a in axes})
        if c.ty == QUAT:
            out += ['@overload', 'def __mul__(self, other: Quaternion) -> Quaternion: ...', '@overload', 'def __mul__(self, other: Vector3) -> Vector3: ...']
        for name, (ty, _, _) in sorted(c.props.items()):
            if name not in c.methods:
                out.append('%s: %s' % (self.word(name), self.type(ty)))
        for name, found in c.methods.items():
            found = one_per(found, lambda o: tuple(self.type(p) for p in o.params))
            for o in found:
                out += ['@overload'] * (len(found) > 1) + ['@staticmethod'] * o.static
                args = ['self'] * (not o.static) + ['a%d: %s' % (n, self.type(p)) for n, p in enumerate(o.params)]
                out.append('def %s(%s) -> %s: ...' % (self.word(name), ', '.join(args), self.type(o.ret)))
        return [head] + ['    ' + line for line in out or ['...']]

    @staticmethod
    def word(name):
        return name + '_' if keyword.iskeyword(name) else name


# -- JavaScript

class JavaScriptStubs:
    WORDS = {FLOAT: 'number', INT: 'number', BOOL: 'boolean', STRING: 'string', VOID: 'void', VEC2: 'Vector2', VEC3: 'Vector3',
             QUAT: 'Quaternion', COLOR: 'Color', ANY: 'any', TYPE: 'any'}

    WORDS[UOBJECT] = 'UnityObject'          # JavaScript has an Object of its own

    def __init__(self, library):
        self.lib = library

    def type(self, ty):
        ty = self.lib.simplify(ty)
        if ty.endswith('[]'):
            return self.type(ty[:-2]) + '[]'
        return self.WORDS.get(ty) or self.lib.names.get(ty) or 'any'

    def text(self):
        out = ['// ' + NOTE, 'declare type int = number;', 'declare type float = number;',
               'declare type EventKind = %s;' % ' | '.join('"%s"' % e for e in EVENTS), '''
/** The prefab this script belongs to. */
declare function prefab(path: string): void;
/** An object of the prefab, by its path from the root; "" is the root itself. */
declare function use(path: string): GameObject;
/** A component of an object of the prefab. */
declare function use<T>(path: string, component: { prototype: T }): T;
/** A type that is not listed here, by its assembly-qualified name. */
declare function extern(typeName: string): any;
/** A constant that can be changed in Unity without touching the script. */
declare function expose<T>(value: T): T;
/** Run the function on this event of the target. */
declare function on(target: any, kind: EventKind | (string & {}), run: (...args: any[]) => void): void;
/** Runs once each time the condition becomes true; the second function when it becomes false. */
declare function when(condition: boolean, run: () => void, otherwise?: () => void): void;
/** Runs the function later; the script goes on at once. */
declare function after(seconds: number, run: () => void): void;''']
        for name, sigs in sorted(functions().items()):
            for sig, ret in sigs:
                out.append('declare function %s(%s): %s;' % (name, ', '.join('%s: %s' % (n, self.type(t)) for n, t in zip('abcd', sig)), self.type(ret)))
        for c in self.lib.classes:
            out += self.declaration(c)
        return '\n'.join(out) + '\n'

    def declaration(self, c):
        if c.enum is not None:
            return ['declare enum %s { %s }' % (c.name, ', '.join(c.enum))]
        out = []
        if c.ty in VALUES:
            out.append('constructor(%s);' % ', '.join('%s%s: number' % (a, '?' if optional(c.ty, a) else '') for a in VALUES[c.ty]))
            c.props.update({a: (FLOAT, True, False) for a in VALUES[c.ty]})
        for name, (ty, writable, static) in sorted(c.props.items()):
            if name not in c.methods:
                out.append('%s%s%s: %s;' % ('static ' * static, 'readonly ' * (not writable), name, self.type(ty)))
        for name, found in c.methods.items():
            for o in one_per(found, lambda o: (o.static, tuple(self.type(p) for p in o.params))):
                out.append('%s%s(%s): %s;' % ('static ' * o.static, name, ', '.join('a%d: %s' % (n, self.type(p)) for n, p in enumerate(o.params)),
                                              self.type(o.ret)))
        base = ' extends ' + self.type(c.base) if c.base else ''
        return ['declare class %s%s {' % (self.type(c.ty), base)] + ['  ' + line for line in out] + ['}']


# -- Rust

RUST_WORDS = frozenset('abstract as async await become box break const continue do dyn else enum extern false final fn for if impl in let '
                       'loop macro match mod move mut override priv pub ref return static struct trait true try type typeof unsafe '
                       'unsized use virtual where while yield'.split())


class RustStubs:
    """Rust has neither overloads nor inheritance. An object is Obj<class>, which leads to the members of
    the class and of its bases; overloads take their arguments as one tuple, and an overload without
    arguments leaves the name to itself: the others are called Name_with."""

    WORDS = {FLOAT: 'f32', INT: 'i32', BOOL: 'bool', STRING: 'String', VOID: '()', VEC2: 'Vector2', VEC3: 'Vector3', QUAT: 'Quaternion',
             COLOR: 'Color'}

    def __init__(self, library):
        self.lib = library
        self.classes = [c for c in library.classes if c.name not in ('Vector4', 'Object', 'String')] + \
                       [c for c in library.classes if c.name == 'Object']
        self.enums = {c.ty for c in self.classes if c.enum}
        self.known = {c.ty: c.name for c in self.classes}

    def type(self, ty):
        ty = self.lib.simplify(ty)
        if ty.endswith('[]'):
            return 'Array<%s>' % self.type(ty[:-2])
        return self.WORDS.get(ty) or self.known.get(ty) or 'Any'

    def takes(self, ty):
        """The type of a parameter: a derived class fits where its base is asked for."""
        name = self.type(ty)
        if ty == STRING:
            return 'impl AsRef<str>'
        return 'impl Into<%s>' % name if self.is_object(ty) else name

    def is_object(self, ty):
        return ty in self.known and ty not in self.enums and ty not in self.WORDS

    @staticmethod
    def word(name):
        return 'r#' + name if name in RUST_WORDS else name + '_' if name in ('self', 'Self', 'super', 'crate') else name

    def text(self):
        traits, classes = [], []
        for c in self.classes:
            if c.enum is not None:
                if c.enum:
                    classes.append('#[derive(Clone, Copy, PartialEq, Debug)]\npub enum %s { %s }' % (c.name, ', '.join(map(self.word, c.enum))))
                else:
                    classes.append('pub type %s = i32;' % c.name)
                continue
            classes += self.declaration(c, traits)
        return RUST_HEAD % NOTE + '\n'.join(classes) + '\n\n/// The argument lists that overloaded methods take.\npub mod args {\n    use super::*;\n' + \
            '\n'.join('    ' + t for t in traits) + '\n}\n'

    def declaration(self, c, traits):
        value = c.ty in self.WORDS
        fields = ['pub %s: %s' % (self.word(n), self.type(ty)) for n, (ty, _, static) in sorted(c.props.items())
                  if not static and n not in VALUES.get(c.ty, '') and not (c.ty == QUAT and n in 'xyzw')]
        inside = c.name + 'Class'
        base = self.known.get(c.base)
        out = ['pub struct %s { %s }' % (inside, ', '.join(fields + (['base: %sClass' % base] if base else [])))]
        if not value:
            out.append('pub type %s = Obj<%s>;' % (c.name, inside))
            chain = [self.known[b] for b in self.lib.api.bases(c.ty)[1:] if b in self.known]
            out += ['impl From<%s> for %s { fn from(_: %s) -> Self { stub() } }' % (c.name, b, c.name) for b in chain]
        else:
            out.append('impl Deref for %s { type Target = %s; fn deref(&self) -> &%s { stub() } }' % (c.name, inside, inside))
        if base:
            out.append('impl Deref for %s { type Target = %sClass; fn deref(&self) -> &%sClass { &self.base } }' % (inside, base, base))
            out.append('impl DerefMut for %s { fn deref_mut(&mut self) -> &mut %sClass { &mut self.base } }' % (inside, base))
        own, shared = [], []
        for name, (ty, _, static) in sorted(c.props.items()):
            if static and name not in c.methods:
                own.append('pub fn %s() -> %s { stub() }' % (self.word(name), self.type(ty)))
                if ('set_' + name) in (self.lib.api.info(c.ty).get('statics') or {}):
                    own.append('pub fn set_%s(_: %s) { }' % (name, self.type(ty)))
        for name, found in c.methods.items():
            for static in (True, False):
                self.method(c, name, one_per([o for o in found if o.static == static], lambda o: tuple(map(self.type, o.params))),
                            own if static else shared, traits)
        if own:
            out.append('impl %s { %s }' % (c.name, '\n    '.join(own)))
        if shared:
            out.append('impl %s { %s }' % (inside, '\n    '.join(shared)))
        return out

    def method(self, c, name, found, out, traits):
        if not found:
            return
        me = '' if found[0].static else '&self'
        empty = [o for o in found if not o.params]
        rest = [o for o in found if o.params]
        for o in empty:
            out.append('pub fn %s(%s) -> %s { stub() }' % (self.word(name), me, self.type(o.ret)))
        name = name + '_with' if empty else self.word(name)
        if len(rest) == 1:
            params = ', '.join(([me] if me else []) + ['_%d: %s' % (n, self.takes(p)) for n, p in enumerate(rest[0].params)])
            out.append('pub fn %s(%s) -> %s { stub() }' % (name, params, self.type(rest[0].ret)))
        elif rest:
            trait = '%s_%s%s' % (c.name, name.replace('r#', ''), '' if me else '_static')
            traits.append('pub trait %s { type Out; }' % trait)
            for o in rest:
                forms = [[self.type(p) for p in o.params]]
                if STRING in o.params:
                    forms.append(["&str" if p == STRING else self.type(p) for p in o.params])
                for f in forms:
                    traits.append('impl %s for %s { type Out = %s; }' % (trait, '(%s)' % ', '.join(f) if len(f) > 1 else f[0], self.type(o.ret)))
            out.append('/// %s' % ' | '.join('(%s)' % ', '.join(map(self.type, o.params)) for o in rest))
            out.append('pub fn %s<A: args::%s>(%s_: A) -> A::Out { stub() }' % (name, trait, me and me + ', '))


RUST_HEAD = '''//! %s
#![allow(non_snake_case, non_camel_case_types, non_upper_case_globals, dead_code, clippy::all)]
use std::marker::PhantomData;
use std::ops::{Add, AddAssign, Deref, DerefMut, Div, DivAssign, Mul, MulAssign, Neg, Sub, SubAssign};

pub use ult_macros::{on, Script};

fn stub<T>() -> T { unimplemented!("this script is compiled by ultc") }

/// An object of the game. T holds the members of its class.
pub struct Obj<T>(PhantomData<T>);
impl<T> Clone for Obj<T> { fn clone(&self) -> Self { *self } }
impl<T> Copy for Obj<T> {}
impl<T> PartialEq for Obj<T> { fn eq(&self, _: &Self) -> bool { stub() } }
impl<T> Deref for Obj<T> { type Target = T; fn deref(&self) -> &T { stub() } }
impl<T> DerefMut for Obj<T> { fn deref_mut(&mut self) -> &mut T { stub() } }
impl<T> std::fmt::Display for Obj<T> { fn fmt(&self, _: &mut std::fmt::Formatter<'_>) -> std::fmt::Result { stub() } }
impl<T> Obj<T> {
    pub fn is_null(&self) -> bool { stub() }
    /// The object as another class; null when it is not one.
    pub fn cast<U>(&self) -> U { stub() }
}

/// A value whose type is not listed here.
#[derive(Clone, Copy, PartialEq, Debug)]
pub struct Any;

/// An array of the game.
pub struct Array<T>(PhantomData<T>);
impl<T> Clone for Array<T> { fn clone(&self) -> Self { *self } }
impl<T> Copy for Array<T> {}
impl<T> Array<T> { pub fn len(&self) -> i32 { stub() } }
impl<T> std::ops::Index<i32> for Array<T> { type Output = T; fn index(&self, _: i32) -> &T { stub() } }
impl<T> std::ops::IndexMut<i32> for Array<T> { fn index_mut(&mut self, _: i32) -> &mut T { stub() } }

pub struct When(());
impl When {
    /// Runs once each time the condition becomes false.
    pub fn otherwise(self, _: impl FnMut()) {}
}
/// Runs once each time the condition becomes true.
pub fn when(_: bool, _: impl FnMut()) -> When { stub() }
/// Runs the closure later; the script goes on at once.
pub fn after(_: f32, _: impl FnMut()) {}

macro_rules! vector {
    ($name:ident, $($axis:ident),+) => {
        #[derive(Clone, Copy, PartialEq, Debug, Default)]
        pub struct $name { $(pub $axis: f32),+ }
        impl $name { pub const fn new($($axis: f32),+) -> Self { $name { $($axis),+ } } }
        impl std::fmt::Display for $name { fn fmt(&self, _: &mut std::fmt::Formatter<'_>) -> std::fmt::Result { stub() } }
        impl Add for $name { type Output = Self; fn add(self, _: Self) -> Self { stub() } }
        impl Sub for $name { type Output = Self; fn sub(self, _: Self) -> Self { stub() } }
        impl Mul<f32> for $name { type Output = Self; fn mul(self, _: f32) -> Self { stub() } }
        impl Mul<$name> for f32 { type Output = $name; fn mul(self, _: $name) -> $name { stub() } }
        impl Div<f32> for $name { type Output = Self; fn div(self, _: f32) -> Self { stub() } }
        impl AddAssign for $name { fn add_assign(&mut self, _: Self) {} }
        impl SubAssign for $name { fn sub_assign(&mut self, _: Self) {} }
        impl MulAssign<f32> for $name { fn mul_assign(&mut self, _: f32) {} }
        impl DivAssign<f32> for $name { fn div_assign(&mut self, _: f32) {} }
    };
}
vector!(Vector2, x, y);
vector!(Vector3, x, y, z);
vector!(Color, r, g, b, a);
impl Neg for Vector2 { type Output = Self; fn neg(self) -> Self { stub() } }
impl Neg for Vector3 { type Output = Self; fn neg(self) -> Self { stub() } }

#[derive(Clone, Copy, PartialEq, Debug, Default)]
pub struct Quaternion { pub x: f32, pub y: f32, pub z: f32, pub w: f32 }
impl Mul for Quaternion { type Output = Self; fn mul(self, _: Self) -> Self { stub() } }
impl Mul<Vector3> for Quaternion { type Output = Vector3; fn mul(self, _: Vector3) -> Vector3 { stub() } }

'''

RUST_MACROS = '''//! The attributes of a script. They change nothing; ultc reads them from the source.
use proc_macro::{Delimiter, Group, TokenStream, TokenTree};

/// #[on(target, kind)]: run the function on this event of the target.
/// Kinds: %s
#[proc_macro_attribute]
pub fn on(arguments: TokenStream, item: TokenStream) -> TokenStream {
    let mut out: TokenStream = "#[allow(dead_code, non_snake_case)]".parse().unwrap();
    let mut tokens: Vec<TokenTree> = item.into_iter().collect();
    if let (Some(target), Some(TokenTree::Group(body))) = (arguments.into_iter().next(), tokens.last().cloned()) {
        // The target counts as used, and a wrong name is an error.
        let mut inside: TokenStream = "let _ = &self.".parse().unwrap();
        inside.extend([target]);
        inside.extend(";".parse::<TokenStream>().unwrap());
        inside.extend(body.stream());
        tokens.pop();
        tokens.push(TokenTree::Group(Group::new(Delimiter::Brace, inside)));
    }
    out.extend(tokens);
    out
}

/// The variables of a script. #[object("path")] is an object of the prefab, #[init(value)] a first value,
/// #[expose(value)] a constant that can be changed in Unity; #[prefab("path")] belongs on the struct.
#[proc_macro_derive(Script, attributes(prefab, object, init, expose))]
pub fn script(_: TokenStream) -> TokenStream {
    TokenStream::new()
}
''' % EVENT_HELP


# -- C#

CSHARP = '''// %s
// Put it next to the scripts, outside of an Editor folder. Unity needs it to compile them; the game never runs it.
using System;
using UnityEngine;

namespace Ult
{
    /// <summary>The prefab the script belongs to.</summary>
    [AttributeUsage(AttributeTargets.Class)]
    public sealed class PrefabAttribute : Attribute { public PrefabAttribute(string path) { } }

    /// <summary>An object of the prefab, by its path from the root; "" is the root itself.</summary>
    [AttributeUsage(AttributeTargets.Field)]
    public sealed class UseAttribute : Attribute { public UseAttribute(string path) { } }

    /// <summary>A constant that can be changed in Unity without touching the script.</summary>
    [AttributeUsage(AttributeTargets.Field)]
    public sealed class ExposeAttribute : Attribute { }

    /// <summary>Runs the method on an event. Kinds: %s</summary>
    [AttributeUsage(AttributeTargets.Method, AllowMultiple = true)]
    public sealed class OnAttribute : Attribute
    {
        public OnAttribute(string kind) { }
        public OnAttribute(string target, string kind) { }
    }

    /// <summary>A script that ultc translates. Do not add it to an object.</summary>
    public abstract class UltScript : MonoBehaviour
    {
        /// <summary>Runs once each time the condition becomes true; the second function when it becomes false.</summary>
        protected static void When(bool condition, Action run, Action otherwise = null) { }

        /// <summary>Runs the function later; the script goes on at once.</summary>
        protected static void After(float seconds, Action run) { }
    }
}
''' % (NOTE, EVENT_HELP)


# -- writing

def python(folder):
    return {'ult.pyi': PythonStubs(Library()).text()}


def javascript(folder):
    return {'ult.d.ts': JavaScriptStubs(Library()).text(),
            'jsconfig.json': '{\n  "compilerOptions": { "checkJs": false, "lib": ["es2020"], "types": [] },\n  "include": ["*.js", "ult.d.ts"]\n}\n'}


def csharp(folder):
    return {'Ult.cs': CSHARP}


def rust(folder):
    scripts = sorted(os.path.basename(p) for p in glob.glob(os.path.join(folder, '*.rs')))
    package = '[package]\nname = "%s"\nversion = "0.0.0"\nedition = "2021"\n'
    return {
        'Cargo.toml': '# Lists the scripts for rust-analyzer; "ultc --types rust" adds new ones.\n' + package % 'scripts' + 'autoexamples = false\n'
                      '\n[dependencies]\nult = { path = "ult-types" }\n'
                      + ''.join('\n[[example]]\nname = "%s"\npath = "%s"\ncrate-type = ["lib"]\n' % (re.sub(r'\W', '_', s[:-3]), s) for s in scripts),
        'ult-types/Cargo.toml': package % 'ult' + '\n[dependencies]\nult_macros = { path = "macros" }\n',
        'ult-types/src/lib.rs': RustStubs(Library()).text(),
        'ult-types/macros/Cargo.toml': package % 'ult_macros' + '\n[lib]\nproc-macro = true\n',
        'ult-types/macros/src/lib.rs': RUST_MACROS,
    }


LANGUAGES = {'python': python, 'javascript': javascript, 'csharp': csharp, 'rust': rust}
KEPT = ('jsconfig.json',)          # belongs to the user once it exists


def write(language, folder):
    """-> the paths that were written"""
    out = []
    for name, text in LANGUAGES[language](folder).items():
        path = os.path.join(folder, *name.split('/'))
        if os.path.exists(path) and (name in KEPT or name == 'Cargo.toml' and not ours(path)):
            continue
        os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
        out.append(path)
    return out


def ours(path):
    with open(path, encoding='utf-8') as f:
        return 'ultc --types' in f.readline()
