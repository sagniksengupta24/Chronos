const path=require('node:path');
const fs=require('node:fs');
const {execFile}=require('node:child_process');
function command(file,doc) {
 if(path.basename(file)==='manifest.json')return ['replay',path.dirname(file),'--verify'];
 if(doc.scenario&&doc.edit&&doc.branch)return ['regress',file];
 if(doc.processes)return ['explore',file,'--dpor'];
 if(doc.calls)return ['history',file];
 if(doc.schema==='chronos.scenario/1')return ['studio',file,'--out',file+'.'+Date.now()+'.html'];
 throw Error('Expected a Chronos scenario, manifest, history, program or branch.');
}
exports.command=command;
exports.activate=function(context){
 const api=require('vscode');
 const out=api.window.createOutputChannel('Chronos');
 context.subscriptions.push(out,api.commands.registerCommand('chronos.verify',()=>{
  try{
   const doc=api.window.activeTextEditor?.document;
   if(!api.workspace.isTrusted||!doc||doc.uri.scheme!=='file'||doc.isDirty)throw Error('Open a saved, local JSON file in a trusted workspace.');
   if(fs.statSync(doc.fileName).size>8*1024*1024)throw Error('Use the CLI for inputs above 8 MiB.');
   const args=command(doc.fileName,JSON.parse(doc.getText()));
   const exe=api.workspace.getConfiguration('chronos').get('binary');
   if(exe!=='chronos'&&!path.isAbsolute(exe))throw Error('Set an absolute binary path.');
   out.show(true);
   return new Promise(resolve=>execFile(exe,['--json',...args],{timeout:90000,maxBuffer:8388608},(err,data,stderr)=>{
    out.appendLine(data||stderr||err?.message||'');
    if(err)api.window.showWarningMessage('Chronos returned '+err.code+'. See Chronos output.');
    else if(args[0]==='studio')api.window.showInformationMessage('Timeline created beside the scenario.');
    resolve({code:err?.code||0,data});
   }));
  }catch(e){api.window.showErrorMessage(e.message)}
 }));
};
