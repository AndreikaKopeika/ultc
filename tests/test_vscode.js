// node tests/test_vscode.js: what the VS Code extension offers for a script.
const assert = require('assert');
const path = require('path');
const { execFileSync } = require('child_process');
const root = path.join(__dirname, '..');
const { Catalogue, Script, chain } = require('../editors/vscode/catalogue');

const python = 'python';
const ultc = (args, input) => {
  try {
    return JSON.parse(execFileSync(python, [path.join(root, 'ultc.py'), ...args], { input: input || '', maxBuffer: 1e9 }));
  } catch (e) { return JSON.parse(e.stdout); }
};
const catalogue = new Catalogue(path.join(root, 'ultc', 'api.json.gz'));
const info = ultc(['--info']);
const source = `use body "" Rigidbody
use screen "Screen" TextMeshPro
use button "Button"
var speed = 0
expose LIMIT = 5
func half(x: float) -> float:
    y = x / 2
    return y
event body fixed:
    way = body.position - fwd
    speed = half(way.magnitude)
    repeat turn 3:
        pass
    # body.
`;
const answer = ultc(['x.ult', '--stdin', '--json'], source);
const at = line => new Script(catalogue, info, answer, line);
const names = (before, line = 11) => at(line).complete(before).map(c => c.name);

assert.deepStrictEqual(chain('x + rb.GetChild(0, f(1)).pos'), ['rb', 'GetChild()', 'pos']);
assert.deepStrictEqual(chain('Time.dt'), ['Time', 'dt']);
assert(names('    body.').includes('AddForce') && names('    body.').includes('velocity') && !names('    body.').includes('get_velocity'));
assert(names('    x = body.transform.GetChild(0).').includes('localPosition'));
assert(names('    x = way.').includes('magnitude'));
assert(names('    x = Time.').includes('fixedDeltaTime') && names('    x = ForceMode.').includes('Impulse'));
assert(names('    screen.te').includes('text') && names('    button.').includes('SetActive'));
assert(names('    sp').includes('speed') && names('    sp').includes('half') && names('    sp').includes('lookrot') && names('    sp').includes('while'));
assert(names('    sp').includes('way') && names('    sp', 13).includes('turn') && !names('    sp', 7).includes('way') && names('    sp', 7).includes('x'));
assert(names('event body ').includes('fixed') && names('event bo').includes('button') && !names('event bo').includes('speed'));
assert(names('use x "a/b" Ri').includes('Rigidbody') && names('var a: ve').includes('vec3') && names('    x = null as Tr').includes('Transform'));
assert.deepStrictEqual([names('    # body.'), names('    print("body.'), names('use na'), names('    x = 1.')], [[], [], [], []]);
assert(names('    print(f"{body.').includes('velocity') && names('    print(f"a {body.mass}" + str(body.').includes('mass'));
assert.deepStrictEqual(at(11).describe('    body.mass'), ['float mass']);
assert(at(11).describe('    body.AddForce').length >= 4 && at(11).describe('    x = lerp').length >= 3);
assert.deepStrictEqual(at(11).describe('    speed'), ['variable speed: float']);
assert.deepStrictEqual(at(11).describe('    way'), ['local way: vec3']);
const call = at(11).signature('    body.AddForce((1, 2, 3), ');
assert(call.argument === 1 && call.labels.some(l => l.includes('ForceMode')));
assert.deepStrictEqual(at(11).signature('    x = half('), { labels: ['half(x: float)'], argument: 0 });
assert.strictEqual(at(11).signature('    x = (1, 2'), null);
console.log('vscode: ok');
