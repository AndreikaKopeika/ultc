// What the names in a .ult script mean: the catalogue of the game plus the last answer of the compiler.
const fs = require('fs');
const zlib = require('zlib');

const SHORT = {
  'System.Single': 'float', 'System.Int32': 'int', 'System.Boolean': 'bool', 'System.String': 'string', 'System.Void': 'void',
  'System.Object': 'object', 'UnityEngine.Vector2': 'vec2', 'UnityEngine.Vector3': 'vec3', 'UnityEngine.Quaternion': 'quat', 'UnityEngine.Color': 'color',
};
const FULL = Object.fromEntries(Object.entries(SHORT).map(([k, v]) => [v, k]));
Object.assign(FULL, { obj: 'UnityEngine.Object', tf: 'UnityEngine.Transform', str: 'System.String' });
const NEAR = ['UnityEngine.', 'System.', 'TMPro.', 'SLZ.Marrow.'];

const display = type => SHORT[type] || type.split('.').pop().replace('+', '.');

class Catalogue {
  constructor(file) {
    this.types = JSON.parse(zlib.gunzipSync(fs.readFileSync(file)).toString('utf8'));
    this.short = new Map();
    for (const name of Object.keys(this.types)) {
      const key = name.split('.').pop();
      if (!this.short.has(key)) this.short.set(key, []);
      this.short.get(key).push(name);
    }
  }

  find(name) {
    const full = FULL[name] || name;
    if (this.types[full]) return full;
    const found = this.short.get(name.replace('.', '+')) || [];
    for (const space of NEAR) {
      const near = found.find(f => f.startsWith(space));
      if (near) return near;
    }
    return found[0] || null;
  }

  *bases(type) {
    for (let t = FULL[type] || type, n = 0; this.types[t] && n < 32; t = this.types[t].base, n++) yield [t, this.types[t]];
  }

  /** name -> { kind, type, signatures }; properties appear without get_ and set_ */
  members(type, isStatic) {
    const out = new Map();
    for (const [, t] of this.bases(type)) {
      for (const [name, value] of Object.entries((isStatic && t.enum) || {})) out.set(name, { kind: 'enum', type, detail: `${display(type)}.${name} = ${value}` });
      for (const [name, sigs] of Object.entries(t[isStatic ? 'statics' : 'methods'] || {})) {
        const access = name.slice(0, 4), property = access === 'get_' || access === 'set_';
        const shown = property ? name.slice(4) : name;
        if (name.startsWith('op_') || (out.has(shown) && access !== 'get_')) continue;
        const parts = sigs[0].split('|');
        if (property) {
          const ty = access === 'get_' ? parts[0] : parts[1] || 'System.Object';
          if (!out.has(shown)) out.set(shown, { kind: 'property', type: ty, detail: `${display(ty)} ${shown}` });
          continue;
        }
        const signatures = sigs.map(s => s.split('|')).map(([ret, ...params]) => `${display(ret)} ${name}(${params.map(display).join(', ')})`);
        out.set(name, { kind: 'method', type: parts[0], signatures, detail: signatures[0] + (sigs.length > 1 ? `  +${sigs.length - 1}` : '') });
      }
      for (const [name, ty] of Object.entries((!isStatic && t.fields) || {})) if (!out.has(name)) out.set(name, { kind: 'property', type: ty, detail: `${display(ty)} ${name}` });
    }
    return out;
  }
}

/** Index of the "(" or "[" that the bracket at `end` closes. */
function opening(text, end) {
  for (let i = end, depth = 0; i >= 0; i--) {
    if (')]'.includes(text[i])) depth++;
    else if ('(['.includes(text[i]) && --depth === 0) return i;
  }
  return -1;
}

/** "x + rb.GetChild(0).pos" -> ["rb", "GetChild()", "pos"] */
function chain(text) {
  const out = [];
  let i = text.length;
  for (;;) {
    let called = '';
    if (text[i - 1] === ')') {
      const open = opening(text, i - 1);
      if (open < 0) return [];
      [i, called] = [open, '()'];
    }
    const word = text.slice(0, i).match(/[A-Za-z_]\w*$/);
    if (!word) return called && text[i] === '(' ? [`(${text.slice(i + 1, text.length)}`] : out.length ? [] : [''];
    out.unshift(word[0] + called);
    i -= word[0].length;
    if (text[i - 1] !== '.') return out;
    i--;
  }
}

class Script {
  /** answer: the output of ultc --json, possibly of a slightly older text. line: where the cursor is. */
  constructor(catalogue, info, answer, line) {
    Object.assign(this, { catalogue, info, line });
    this.symbols = new Map();
    for (const s of (answer && answer.symbols) || []) this.symbols.set(s.name, s);
    for (const l of ((answer && answer.locals) || []).filter(l => l.line <= line && l.end >= line)) this.symbols.set(l.name, { ...l, kind: 'local', detail: '' });
  }

  /** -> { type, isStatic } of the names joined by dots, or null */
  resolve(names) {
    const [first, ...rest] = names, name = first.replace('()', ''), symbol = this.symbols.get(name);
    let at = null;
    if (symbol && symbol.type) at = { type: this.catalogue.find(symbol.type) || symbol.type, isStatic: symbol.kind === 'type' };
    else if (this.info.builtins[name]) at = { type: this.info.builtins[name][0].type, isStatic: false };
    else if (this.info.constants[name]) at = { type: this.info.constants[name], isStatic: false };
    else if (!first.endsWith('()') && this.catalogue.find(name)) at = { type: this.catalogue.find(name), isStatic: true };
    for (const part of rest) {
      const m = at && this.catalogue.members(at.type, at.isStatic).get(part.replace('()', ''));
      const nested = at && at.isStatic && this.catalogue.find(`${at.type}+${part}`);
      at = m ? { type: m.type, isStatic: false } : nested ? { type: nested, isStatic: true } : null;
    }
    return at;
  }

  complete(before) {
    if (this.quiet(before) || /\b\d+\.\w*$/.test(before)) return [];
    const member = before.match(/^(.*)\.\w*$/);
    if (member) {
      const at = this.resolve(chain(member[1]));
      if (!at) return [];
      return [...this.catalogue.members(at.type, at.isStatic)].map(([name, m]) => ({ name, kind: m.kind, detail: m.detail }));
    }
    if (/^\s*event\s+\w+\s+\w*$/.test(before)) return this.info.events.map(e => ({ name: e.name, kind: 'event', detail: e.detail }));
    if (/^\s*event\s+\w*$/.test(before)) return [...this.symbols.values()].filter(s => s.kind === 'target').map(s => this.symbol(s));
    const types = () => [...this.catalogue.short.keys()].filter(n => /^[A-Z]\w*$/.test(n)).map(name => ({ name, kind: 'type', order: '3' }));
    if (/^\s*use\s+\w+\s+"[^"]*"\s+\w*$/.test(before) || /(\bas|:|->|\btypeof)\s*\w*$/.test(before) && !/^\s*(if|elif|else|when|while|repeat|after)\b.*:\s*\w*$/.test(before))
      return [...Object.keys(FULL).map(name => ({ name, kind: 'type', order: '1' })), ...types()];
    if (/^\s*(use|var|vec|flag|const|expose|func|def|timer|static)\s+\w*$/.test(before)) return [];
    return [
      ...[...this.symbols.values()].map(s => ({ ...this.symbol(s), order: '0' })),
      ...Object.entries(this.info.builtins).map(([name, sigs]) => ({ name, kind: 'function', detail: sigs[0].text, order: '1' })),
      ...Object.entries(this.info.constants).map(([name, type]) => ({ name, kind: 'const', detail: display(type), order: '1' })),
      ...this.info.keywords.map(name => ({ name, kind: 'keyword', order: '2' })),
      ...types(),
    ];
  }

  symbol(s) {
    return { name: s.name, kind: s.kind, detail: [display(s.type || ''), s.detail].filter(Boolean).join('  ') };
  }

  /** Inside a comment, or in a text and outside of its {holes} */
  quiet(before) {
    let text = false, format = false, hole = 0;
    for (let i = 0; i < before.length; i++) {
      const c = before[i];
      if (text && hole === 0) {
        if (c === '\\') i++;
        else if (c === '"') text = false;
        else if (c === '{' && format) before[i + 1] === '{' ? i++ : hole++;
      } else if (c === '"') { text = true; format = before[i - 1] === 'f'; hole = 0; } else if (c === '}' && hole) hole--;
      else if (c === '#') return true;
    }
    return text && hole === 0;
  }

  /** Lines about the last name of the text */
  describe(before) {
    if (this.quiet(before)) return [];
    const names = chain(before), last = names[names.length - 1];
    if (names.length > 1) {
      const at = this.resolve(names.slice(0, -1)), m = at && this.catalogue.members(at.type, at.isStatic).get(last);
      return m ? m.signatures || [m.detail] : [];
    }
    const s = this.symbols.get(last);
    if (s) return [`${s.kind === 'state' ? 'variable' : s.kind} ${s.name}${s.type ? ': ' + display(s.type) : ''}${s.detail ? '  ' + s.detail : ''}`];
    if (this.info.builtins[last]) return this.info.builtins[last].map(b => b.text);
    if (this.info.constants[last]) return [`${last}: ${display(this.info.constants[last])}`];
    const event = this.info.events.find(e => e.name === last);
    if (event && /^\s*event\b/.test(before)) return [event.detail];
    const type = this.catalogue.find(last);
    return type ? [type] : [];
  }

  /** The function whose arguments are being written: { labels, argument } */
  signature(before) {
    let depth = 0, argument = 0;
    for (let i = before.length - 1; i >= 0; i--) {
      if (')]'.includes(before[i])) depth++;
      else if ('(['.includes(before[i])) {
        if (depth-- > 0) continue;
        const names = chain(before.slice(0, i));
        if (!names.length || !names[0]) { argument = 0; depth = 0; continue; }
        const last = names[names.length - 1], s = this.symbols.get(last);
        if (names.length > 1) {
          const at = this.resolve(names.slice(0, -1)), m = at && this.catalogue.members(at.type, at.isStatic).get(last);
          return m && m.signatures ? { labels: m.signatures, argument } : null;
        }
        if (s) return s.detail.includes('(') ? { labels: [s.detail], argument } : null;
        return this.info.builtins[last] ? { labels: this.info.builtins[last].map(b => b.text), argument } : null;
      } else if (before[i] === ',' && depth === 0) argument++;
    }
    return null;
  }
}

module.exports = { Catalogue, Script, chain, display };
