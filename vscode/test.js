const {command}=require('./extension.js'),assert=require('node:assert/strict');
assert.deepEqual(command('/tmp/x y/manifest.json',{}),['replay','/tmp/x y','--verify']);
for(const [kind,target] of [['calls','history'],['processes','explore']])assert.equal(command('a.json',{[kind]:[]})[0],target);
assert.equal(command('b.json',{scenario:{},edit:{},branch:{}})[0],'regress');
assert.equal(command('c.json',{schema:'chronos.scenario/1'})[0],'studio');
assert.ok(command('/tmp/dir with spaces/s.json',{schema:'chronos.scenario/1'})[3].startsWith('/tmp/dir with spaces/s.json.'));
assert.throws(()=>command('a.json',{}));
console.log('vscode routing tests passed');
