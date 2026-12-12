'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const app = fs.readFileSync('frontend/app.js', 'utf8');
const vault = fs.readFileSync('backend/app/evidence_vault.py', 'utf8');

function extractFunction(name) {
  const start = app.search(new RegExp('(?:async\\s+)?function\\s+' + name + '\\s*\\('));
  assert.notEqual(start, -1, name + ' should exist');
  const next = app.slice(start + 1).search(/\n(?:async\s+)?function\s+|\n\$\(/);
  return app.slice(start, next < 0 ? undefined : start + 1 + next).trim();
}
function context(extra = {}) {
  return vm.createContext({
    Date, Number, String, RegExp, encodeURIComponent,
    escapeHtml: value => String(value ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])),
    caseDate: value => value ? new Date(value).toISOString() : '—',
    fmtBytes: value => String(value) + ' B',
    ...extra
  });
}
function runFunction(name, ctx) {
  vm.runInContext(extractFunction(name), ctx);
}

test('only an expired, available, unheld file is offered to a Super Admin', () => {
  const ctx = context({signedInUser:{role:'super_admin'}});
  runFunction('canDeleteEvidenceFile', ctx);
  const now = Date.parse('2026-12-13T00:00:00Z');
  const base = {available:true, retention_until:'2026-12-12T00:00:00Z', legal_hold:false};
  assert.equal(ctx.canDeleteEvidenceFile(base, {role:'super_admin'}, now), true);
  assert.equal(ctx.canDeleteEvidenceFile(base, {role:'investigator'}, now), false);
  assert.equal(ctx.canDeleteEvidenceFile({...base, legal_hold:true}, {role:'super_admin'}, now), false);
  assert.equal(ctx.canDeleteEvidenceFile({...base, retention_until:'2026-12-14T00:00:00Z'}, {role:'super_admin'}, now), false);
  assert.equal(ctx.canDeleteEvidenceFile({...base, retention_until:'invalid'}, {role:'super_admin'}, now), false);
  assert.equal(ctx.canDeleteEvidenceFile({...base, available:false}, {role:'super_admin'}, now), false);
  assert.equal(ctx.canDeleteEvidenceFile({...base, deleted_at:'2026-12-12T00:00:00Z'}, {role:'super_admin'}, now), false);
});

test('rendering exposes retention and legal-hold state, and hides deletion for non-admins', () => {
  const box = {innerHTML:'', textContent:'', querySelectorAll:()=>[]};
  const ctx = context({signedInUser:{role:'investigator'},$:()=>box});
  runFunction('canDeleteEvidenceFile',ctx);
  runFunction('renderEvidenceFiles',ctx);
  ctx.renderEvidenceFiles([
    {id:'file1',original_filename:'report.pdf',size_bytes:10,scan_status:'clean',legal_hold:true,
     retention_until:'2026-12-20T00:00:00Z',available:true,sha256:'hash',uploaded_by:'analyst',uploaded_at:'2026-12-01T00:00:00Z'}
  ]);
  assert.match(box.innerHTML,/Retention deadline:/);
  assert.match(box.innerHTML,/Deletion blocked: legal hold is active/);
  assert.match(box.innerHTML,/role="status"/);
  assert.doesNotMatch(box.innerHTML,/data-delete-evidence=/);
});

test('delete confirmation cancellation and non-Super-Admin attempts do not call the API', async () => {
  let calls=0;
  const ctx=context({selectedCaseId:'case 1',signedInUser:{role:'investigator'},
    confirm:()=>{throw new Error('confirmation should not be requested');},
    api:async()=>{calls++;},openCase:async()=>{},msg:()=>{},$:()=>({})});
  runFunction('deleteEvidenceFile',ctx);
  await ctx.deleteEvidenceFile('file/1');
  assert.equal(calls,0);
  ctx.signedInUser={role:'super_admin'};
  ctx.confirm=()=>false;
  await ctx.deleteEvidenceFile('file/1');
  assert.equal(calls,0);
});

test('confirmed deletion uses the encoded selected-case route and refreshes only that case', async () => {
  const calls=[];
  const ctx=context({selectedCaseId:'tenant case/1',signedInUser:{role:'super_admin'},
    confirm:()=>true,api:async(path,options)=>calls.push([path,options]),
    openCase:async(id)=>calls.push(['open',id]),msg:()=>{},$:()=>({})});
  runFunction('deleteEvidenceFile',ctx);
  await ctx.deleteEvidenceFile('file/2');
  assert.equal(JSON.stringify(calls[0]),JSON.stringify(['/api/v1/cases/tenant%20case%2F1/evidence/files/file%2F2',{method:'DELETE'}]));
  assert.deepEqual(calls[1],['open','tenant case/1']);
});

test('known server conflict states are presented without raw error details', () => {
  const ctx=context();
  runFunction('evidenceDeletionError',ctx);
  assert.equal(ctx.evidenceDeletionError({status:409,message:'Evidence file is under legal hold'}),'Deletion is blocked by the active legal hold.');
  assert.equal(ctx.evidenceDeletionError({status:409,message:'Evidence is retained until 2027-01-01T00:00:00+00:00'}),'Deletion is blocked by the retention period until 2027-01-01T00:00:00+00:00.');
  assert.equal(ctx.evidenceDeletionError({status:409,message:'private provider detail'}),'Deletion is blocked by a server-side retention or legal-hold rule. Refresh the case and try again only if authorized.');
  assert.equal(ctx.evidenceDeletionError({status:409,message:'Evidence is retained until 2027-01-01T00:00:00+00:00 extra internal detail'}),'Deletion is blocked by a server-side retention or legal-hold rule. Refresh the case and try again only if authorized.');
  assert.equal(ctx.evidenceDeletionError({status:500,message:'internal database path /private/data.sqlite'}),'Evidence deletion could not be completed. Check your access and refresh the case.');
  assert.equal(ctx.evidenceDeletionError({status:410,message:'sensitive details'}),'This evidence file is already deleted.');
});

test('backend endpoint retains role, recent-authentication, tenant and deletion guards', () => {
  assert.match(vault, /@router\.delete\("\/\{case_id\}\/evidence\/files\/\{file_id\}"\)/);
  assert.match(vault, /user=Depends\(require_roles\(SUPER_ADMIN\)\)/);
  assert.match(vault, /_step_up=Depends\(require_recent_authentication\)/);
  assert.match(vault, /ensure_case\(db, case_id, user\)/);
  assert.match(vault, /if row\["legal_hold"\]:\s*raise HTTPException\(status_code=409/);
  assert.match(vault, /if row\["retention_until"\] > utc_now\(\):\s*raise HTTPException\(status_code=409/);
});
