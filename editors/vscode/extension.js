// Problems, completion, hover, signatures and "go to definition" for ultc scripts.
const vscode = require('vscode');
const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');
const { Catalogue, Script } = require('./catalogue');

const LANGUAGES = { ult: '.ult', python: '.py', javascript: '.js', csharp: '.cs', rust: '.rs' };
const TYPES = { python: 'python', javascript: 'javascript', csharp: 'csharp', rust: 'rust' };
// How to tell that a file of another language is a script for ultc.
const MARKS = { python: /^\s*(from|import) ult\b/m, javascript: /\bult\.d\.ts\b|^const \w+ = use\(/m, csharp: /:\s*UltScript\b/, rust: /^\s*use ult::/m };

let catalogue = null, info = null, problems, output;
const results = new Map();          // uri -> the last answer of the compiler
const timers = new Map(), running = new Map();

const isScript = d => d.languageId === 'ult' || Boolean(MARKS[d.languageId] && MARKS[d.languageId].test(d.getText()));

function ultcPath(document) {
  const set = vscode.workspace.getConfiguration('ultc').get('path');
  const folders = (vscode.workspace.workspaceFolders || []).map(f => f.uri.fsPath);
  const places = [set, path.join(__dirname, 'ultc.py'), path.join(__dirname, '..', '..', 'ultc.py')];
  for (const f of folders) places.push(path.join(f, 'ultc.py'), path.join(f, 'Assets/Editor/ultc/ultc.py'), path.join(f, 'Assets/ultc/ultc.py'));
  for (let dir = document && path.dirname(document.fileName); dir && dir !== path.dirname(dir); dir = path.dirname(dir)) places.push(path.join(dir, 'ultc.py'));
  return places.find(p => p && fs.existsSync(p));
}

function run(document, args, input) {
  const script = ultcPath(document);
  if (!script) return Promise.reject(new Error('ultc.py was not found. Set "ultc.path" in the settings.'));
  const python = vscode.workspace.getConfiguration('ultc').get('python') || (process.platform === 'win32' ? 'python' : 'python3');
  let child;
  const done = new Promise((resolve, reject) => {
    child = spawn(python, [script, ...args], { env: { ...process.env, PYTHONIOENCODING: 'utf-8' } });
    let out = '', errors = '';
    child.stdout.setEncoding('utf8').on('data', s => { out += s; });
    child.stderr.setEncoding('utf8').on('data', s => { errors += s; });
    child.on('error', e => reject(new Error(`cannot run ${python}: ${e.message}`)));
    child.on('close', () => out ? resolve(out) : reject(new Error(errors || 'stopped')));
    child.stdin.on('error', () => {});
    child.stdin.end(input || '');
  });
  done.stop = () => child.kill();
  return done;
}

async function load(document) {
  if (catalogue) return;
  const script = ultcPath(document);
  if (!script) return;
  catalogue = new Catalogue(path.join(path.dirname(script), 'ultc', 'api.json.gz'));
  info = JSON.parse(await run(document, ['--info']));
}

// -- problems

function changed(document) {
  if (!LANGUAGES[document.languageId]) return;
  clearTimeout(timers.get(document.uri.toString()));
  timers.set(document.uri.toString(), setTimeout(() => check(document), 250));
}

async function check(document) {
  const key = document.uri.toString();
  if (running.has(key)) running.get(key).stop();
  if (document.isClosed || !isScript(document)) { problems.delete(document.uri); results.delete(key); return; }
  const version = document.version;
  const job = run(document, [document.fileName, '--stdin', '--json'], document.getText());
  if (job.stop) running.set(key, job);
  try {
    const answer = JSON.parse(await job);
    if (document.version !== version) return;
    results.set(key, answer);
    problems.set(document.uri, answer.diagnostics.map(d => {
      const line = Math.max(0, d.line - 1), start = Math.max(0, d.col - 1);
      const word = document.lineAt(Math.min(line, document.lineCount - 1)).text.slice(start).match(/^\w+/);
      const range = new vscode.Range(line, start, line, start + Math.max(d.length || 1, word ? word[0].length : 1));
      const out = new vscode.Diagnostic(range, d.message, d.severity === 'error' ? vscode.DiagnosticSeverity.Error : vscode.DiagnosticSeverity.Warning);
      out.source = 'ultc';
      return out;
    }));
  } catch (e) {
    if (e.message !== 'stopped') output.appendLine(e.message);
  } finally {
    if (running.get(key) === job) running.delete(key);
  }
}

// -- what is under the cursor

const scriptAt = (document, position) =>
  new Script(catalogue, info, results.get(document.uri.toString()), position.line + 1);

const KINDS = { method: 'Method', property: 'Property', enum: 'EnumMember', type: 'Class', function: 'Function', target: 'Variable', state: 'Variable',
                local: 'Variable', const: 'Constant', expose: 'Constant', macro: 'Function', keyword: 'Keyword', event: 'Event' };

async function complete(document, position) {
  await load(document);
  if (!catalogue) return [];
  const before = document.lineAt(position).text.slice(0, position.character);
  return scriptAt(document, position).complete(before).map(c => {
    const item = new vscode.CompletionItem(c.name, vscode.CompletionItemKind[KINDS[c.kind]]);
    item.detail = c.detail;
    if (c.order) item.sortText = c.order + c.name;
    return item;
  });
}

async function hover(document, position) {
  await load(document);
  const range = document.getWordRangeAtPosition(position, /[A-Za-z_]\w*/);
  const answer = results.get(document.uri.toString());
  const lines = [];
  if (catalogue && range && document.languageId === 'ult') {
    const text = document.lineAt(position).text.slice(0, range.end.character);
    lines.push(...scriptAt(document, position).describe(text));
  }
  const cost = answer && answer.lines.find(l => l.line === position.line + 1);
  const out = [];
  if (lines.length) out.push(new vscode.MarkdownString().appendCodeblock(lines.slice(0, 12).join('\n'), 'csharp'));
  if (cost) out.push(`This line makes ${cost.calls} call${cost.calls === 1 ? '' : 's'}.`);
  return out.length ? new vscode.Hover(out, range) : null;
}

async function signature(document, position) {
  await load(document);
  if (!catalogue) return null;
  const found = scriptAt(document, position).signature(document.lineAt(position).text.slice(0, position.character));
  if (!found || !found.labels.length) return null;
  const help = new vscode.SignatureHelp();
  help.signatures = found.labels.map(label => {
    const s = new vscode.SignatureInformation(label), inside = label.slice(label.indexOf('(') + 1, label.lastIndexOf(')'));
    s.parameters = inside ? inside.split(', ').map(p => new vscode.ParameterInformation(p)) : [];
    return s;
  });
  help.activeParameter = found.argument;
  help.activeSignature = Math.max(0, help.signatures.findIndex(s => s.parameters.length > found.argument));
  return help;
}

function definition(document, position) {
  const range = document.getWordRangeAtPosition(position, /[A-Za-z_]\w*/), answer = results.get(document.uri.toString());
  if (!range || !answer) return null;
  const found = answer.symbols.find(s => s.name === document.getText(range));
  return found ? new vscode.Location(document.uri, new vscode.Position(found.line - 1, 0)) : null;
}

function outline(document) {
  const answer = results.get(document.uri.toString());
  if (!answer) return [];
  return answer.symbols.map(s => {
    const range = document.lineAt(Math.min(s.line, document.lineCount) - 1).range;
    return new vscode.DocumentSymbol(s.name, s.type.split('.').pop(), vscode.SymbolKind[{ function: 'Function', macro: 'Function', const: 'Constant', expose: 'Constant' }[s.kind] || 'Variable'], range, range);
  });
}

async function writeTypes() {
  const document = vscode.window.activeTextEditor && vscode.window.activeTextEditor.document;
  if (!document || !TYPES[document.languageId]) {
    vscode.window.showErrorMessage('Open a Python, JavaScript, C# or Rust script first; the files are written next to it.');
    return;
  }
  try {
    const written = await run(document, [path.dirname(document.fileName), '--types', TYPES[document.languageId]]);
    vscode.window.showInformationMessage('Written: ' + written.trim().split(/\r?\n/).map(f => path.basename(f)).join(', '));
  } catch (e) {
    vscode.window.showErrorMessage(e.message);
  }
}

function activate(context) {
  problems = vscode.languages.createDiagnosticCollection('ultc');
  output = vscode.window.createOutputChannel('ultc');
  const ult = { language: 'ult' }, all = Object.keys(LANGUAGES).map(language => ({ language }));
  context.subscriptions.push(
    problems, output,
    vscode.workspace.onDidOpenTextDocument(changed),
    vscode.workspace.onDidChangeTextDocument(e => changed(e.document)),
    vscode.workspace.onDidCloseTextDocument(d => { problems.delete(d.uri); results.delete(d.uri.toString()); }),
    vscode.languages.registerCompletionItemProvider(ult, { provideCompletionItems: complete }, '.'),
    vscode.languages.registerHoverProvider(all, { provideHover: hover }),
    vscode.languages.registerSignatureHelpProvider(ult, { provideSignatureHelp: signature }, '(', ','),
    vscode.languages.registerDefinitionProvider(ult, { provideDefinition: definition }),
    vscode.languages.registerDocumentSymbolProvider(ult, { provideDocumentSymbols: outline }),
    vscode.commands.registerCommand('ultc.writeTypes', writeTypes));
  vscode.workspace.textDocuments.forEach(changed);
  return { results };
}

module.exports = { activate, deactivate() { running.forEach(job => job.stop()); } };
