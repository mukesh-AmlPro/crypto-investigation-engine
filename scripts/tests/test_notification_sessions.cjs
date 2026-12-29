'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../../frontend/notifications.js'), 'utf8');

function workspace(api) {
  const nodes = {};
  for (const id of ['appShell','notifBell','notifCount','notifPanel','notifList','notifToast']) {
    const classes = new Set(['hidden']);
    nodes[id] = {
      innerHTML:'', textContent:'', setAttribute(k,v){ this[k]=v; },
      classList:{ contains:k=>classes.has(k), add:k=>classes.add(k), remove:k=>classes.delete(k),
        toggle:(k,on)=>on ? classes.add(k) : classes.delete(k) }
    };
  }
  let changed;
  const ctx = {
    document:{ getElementById:id=>nodes[id], querySelector:()=>null,
      addEventListener(name,fn){ if(name==='DOMContentLoaded') fn(); } },
    MutationObserver:class { observe(){} constructor(fn){ changed=fn; } },
    setInterval(){}, clearInterval(){}, setTimeout(){}, clearTimeout(){},
    api, escapeHtml:String, fmtTime:String, signedInUser:null
  };
  vm.runInNewContext(source,ctx);
  function session(role) {
    ctx.signedInUser = role ? { role } : null;
    nodes.appShell.classList.toggle('hidden',!role);
    changed();
  }
  return { nodes, session, refresh:ctx.amlNotifications.refresh };
}
const flush = () => new Promise(resolve=>setImmediate(resolve));
const signup = { id:1, signup_status:'pending', email:'private@example.invalid', display_name:'Applicant' };

test('only super admins request signups and sign-out clears the panel, badge and toast', async()=>{
  let requests=0;
  const {nodes,session,refresh}=workspace(async url=>{
    if(url.endsWith('/signups')) return {items:++requests===1 ? [] : [signup]};
    return {items:[]};
  });
  session('super_admin');
  await flush();
  await refresh();
  assert.match(nodes.notifList.innerHTML,/private@example/);
  assert.match(nodes.notifToast.innerHTML,/Applicant/);
  session(null);
  assert.equal(nodes.notifList.innerHTML,'');
  assert.equal(nodes.notifToast.innerHTML,'');
  assert.equal(nodes.notifCount.textContent,'');
  assert.equal(nodes.notifBell['aria-expanded'],'false');
  session('analyst');
  await flush();
  assert.equal(requests,2);
  assert.match(nodes.notifList.innerHTML,/caught up/);
});

test('a response arriving after account change cannot overwrite the current inbox', async()=>{
  let resolveOld;
  const old = new Promise(resolve=>{ resolveOld=resolve; });
  let calls=0;
  const {nodes,session}=workspace(async url=>url.includes('/monitoring/') ?
    (++calls===1 ? old : {items:[{id:2,title:'Current'}]}) : {items:[]});
  session('analyst');
  session(null);
  session('analyst');
  await flush();
  resolveOld({items:[{id:1,title:'Previous'}]});
  await flush();
  assert.match(nodes.notifList.innerHTML,/Current/);
  assert.doesNotMatch(nodes.notifToast.innerHTML,/Previous/);
});

test('unavailable label corrections cannot produce an all-clear', async()=>{
  const {nodes,session}=workspace(async url=>{
    if(url.includes('/labels/')) throw new Error('unavailable');
    return {items:[]};
  });
  session('analyst');
  await flush();
  assert.equal(nodes.notifCount.textContent,'?');
  assert.match(nodes.notifList.innerHTML,/label correction/i);
  assert.doesNotMatch(nodes.notifList.innerHTML,/caught up/);
});
