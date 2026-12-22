'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, 'flock_app/web_assets/app.js'), 'utf8');
function slice(from, to) {
  const start = source.indexOf(from);
  const stop = source.indexOf(to, start + from.length);
  assert.ok(start >= 0 && stop > start, 'expected current renderer boundaries');
  return source.slice(start, stop);
}
const nodes = new Map();
const node = key => {
  if (!nodes.has(key)) nodes.set(key, {});
  return nodes.get(key);
};
const context = vm.createContext({
  document: {querySelector:node}, text:(n,t)=>{n.textContent=t;},
  fetch:()=>{assert.fail('simulation must not use fetch');},
  request:()=>{assert.fail('simulation must not use API');}
});
node('#playground-run').addEventListener = (event, handler) => {
  assert.equal(event, 'click'); node('#playground-run').click = handler;
};
vm.runInContext(slice('  function resetPlayground()', '  function showLogin()') +
  slice('  document.querySelector("#playground-run").addEventListener', '  for (const button of document.querySelectorAll(".refresh"))'), context);
for (const [value, label] of [['notes', 'Archivist (simulated)'], ['review', 'Reviewer (simulated)']]) {
  node('#playground-fixture').value = value;
  node('#playground-run').click();
  assert.ok(node('#playground-output').textContent.startsWith(label));
  assert.match(node('#playground-input').textContent, /clean-install result missing/);
}
console.log('Playground simulation renderer: two seats, labelled results, no API calls');
