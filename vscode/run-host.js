const {runTests}=require('@vscode/test-electron');
const fs=require('node:fs'),os=require('node:os'),path=require('node:path');
(async()=>{
 const d=fs.mkdtempSync(path.join(os.tmpdir(),'chronos host '));
 const demo=path.join(d,'checkout replay');
 fs.cpSync(path.resolve(__dirname,'../validation/demo/checkout-bad'),demo,{recursive:true});
 try{
  await runTests({
   vscodeExecutablePath:process.env.VSCODE_EXECUTABLE_PATH,
   extensionDevelopmentPath:__dirname,
   extensionTestsPath:path.join(__dirname,'host-test.js'),
   launchArgs:[demo,...(process.env.CHRONOS_HEADLESS?['--ozone-platform=headless']:[]),'--user-data-dir='+path.join(d,'profile'),'--extensions-dir='+path.join(d,'extensions'),'--disable-gpu','--disable-telemetry','--skip-welcome','--disable-workspace-trust','--disable-updates','--disable-extensions'],
   extensionTestsEnv:{PATH:path.resolve(process.env.CARGO_TARGET_DIR||'target','release')+path.delimiter+process.env.PATH}
  });
 }finally{fs.rmSync(d,{recursive:true,force:true});}
})().catch(e=>{console.error(e);process.exitCode=1;});
