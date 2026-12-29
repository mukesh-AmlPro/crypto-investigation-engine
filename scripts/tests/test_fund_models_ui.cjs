'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
const start = source.indexOf("$('wFmBtn').addEventListener");
const end = source.indexOf("$('wRcBtn').addEventListener", start);
assert.ok(start >= 0 && end > start);

function setup(api) {
  const ui = {wFmTx:{value:'abc'}, wFmAsset:{value:'USDT'}, wFmOut:{textContent:'Old result'},
    wFmBtn:{addEventListener(type,fn){ this.click=fn; }}};
  const bind = new Function('$','api','p','esc','fmtTime','table','notify',source.slice(start,end));
  bind(id=>ui[id],api,{network:'tron',address:'T1'},s=>String(s).replaceAll('<','&lt;'),String,()=>'',()=>{});
  return ui;
}

test('fund models show the escaped contract and preserve token ID zero',async()=>{
  const ui=setup(async()=>({models:{},contract:'TAbC<img>',token_id:0}));
  await ui.wFmBtn.click();
  assert.match(ui.wFmOut.innerHTML,/TAbC&lt;img>/);
  assert.doesNotMatch(ui.wFmOut.innerHTML,/<img>/);
  assert.match(ui.wFmOut.innerHTML,/Token ID 0/);
});

test('a rejected lookup clears earlier attribution and re-enables the button',async()=>{
  const ui=setup(async()=>{throw new Error('ambiguous');});
  await ui.wFmBtn.click();
  assert.equal(ui.wFmOut.textContent,'');
  assert.equal(ui.wFmBtn.disabled,false);
});

test('a late response cannot replace the next wallet’s results',async()=>{
  const ui=setup(async()=>({models:{},contract:'earlier'}));
  const pending=ui.wFmBtn.click();
  ui.wFmOut={innerHTML:'new wallet'};
  await pending;
  assert.equal(ui.wFmOut.innerHTML,'new wallet');
});
