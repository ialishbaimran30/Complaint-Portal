// Run after npm run build. Tests local production routes only; no account data.
import { spawn } from 'node:child_process';
import assert from 'node:assert/strict';
const port=45000+Math.floor(Math.random()*10000);
const child=spawn(process.execPath,['serve.mjs'],{env:{...process.env,PORT:String(port)},stdio:'ignore'});
try {
  let ready=false;
  for(let i=0;i<50;i++) {
    try {if((await fetch(`http://127.0.0.1:${port}/`)).ok){ready=true;break;}} catch { /* starting */ }
    await new Promise(resolve=>setTimeout(resolve,100));
  }
  assert.ok(ready,'Production server did not start');
  for(const route of ['/verify-backup-email','/reset-password','/staff/forgot-password?as=admin','/staff/reset-password?as=hod','/staff/verify-email?as=admin','/admin/account','/hod/account','/hod/complaints/71','/unknown.route']) {
    const result=await fetch(`http://127.0.0.1:${port}${route}`);
    assert.equal(result.status,200);
    assert.match(await result.text(),/id="root"/);
  }
  assert.equal((await fetch(`http://127.0.0.1:${port}/.env`)).status,404);
  console.log('PASS: production SPA verification/reset/HOD routes, unknown-route fallback and private-path exclusion');
} finally {child.kill();}
