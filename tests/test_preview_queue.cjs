'use strict';
const assert = require('node:assert/strict');
const {PreviewQueue} = require('../integrations/agent-panel/preview-queue');

async function main() {
  // Storage survives disposal of the old extension host, as VS Code globalState does.
  let stored = [];
  const storage = {get: () => structuredClone(stored), update: async (_, value) => {stored = structuredClone(value);}};
  let folderAdded = false;
  const dispatched = [];
  const event = {root:'root',request:'request-1',project_dir:'firmware'};
  const oldHost = new PreviewQueue(storage, () => folderAdded, async entry => {dispatched.push(entry.request);});
  await oldHost.save(event);
  assert.equal(stored.length, 1, 'must persist before changing folders');
  await oldHost.resume();
  assert.equal(dispatched.length, 0, 'cannot dispatch into the wrong workspace');
  folderAdded = true;
  const newHost = new PreviewQueue(storage, () => folderAdded, async entry => {dispatched.push(entry.request);});
  await newHost.resume();
  assert.deepEqual(dispatched, ['request-1'], 'new host resumes saved request');
  assert.equal(stored.length, 0, 'completed requests removed');
  await newHost.resume();
  assert.equal(dispatched.length, 1, 'must not redispatch after completion');

  let release;
  const blocked = new Promise(resolve => {release=resolve;});
  let count = 0;
  const coalescing = new PreviewQueue(storage, () => true, async () => {count++;await blocked;});
  await coalescing.save(event);
  const first = coalescing.resume();
  const second = coalescing.resume();
  release();
  await Promise.all([first,second]);
  assert.equal(count, 1, 'folder event and startup cannot double-dispatch');

  const failing = new PreviewQueue(storage, () => true, async () => {throw Error('host interrupted');});
  await failing.save(event);
  await assert.rejects(failing.resume(), /interrupted/);
  assert.equal(stored.length, 1, 'interruption must preserve request for next host');
  const expired = new PreviewQueue(storage, () => true, async () => {throw Error('expired');}, () => Date.now()+7200000);
  await expired.resume();
  assert.equal(expired.entries().length, 0, 'old requests expire');
  console.log('6 preview queue checks passed, including extension-host restart.');
}
main().catch(error=>{console.error(error);process.exitCode=1;});
