const assert=require('node:assert/strict');
const path=require('node:path');
exports.run=async function(){
 const api=require('vscode');
 const extension=api.extensions.getExtension('chronos-local.chronos-replay');
 assert.ok(extension);
 await extension.activate();
 assert.ok(extension.isActive);
 assert.ok((await api.commands.getCommands()).includes('chronos.verify'));
 const doc=await api.workspace.openTextDocument(path.join(api.workspace.workspaceFolders[0].uri.fsPath,'manifest.json'));
 await api.window.showTextDocument(doc);
 const result=await api.commands.executeCommand('chronos.verify');
 assert.equal(result.code,0);
 assert.equal(JSON.parse(result.data).verified,true);
 console.log('CHRONOS_VERIFIED_REAL_EDITOR',api.version,extension.packageJSON.version);
};
