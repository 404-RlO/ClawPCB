'use strict';
// A single-folder -> multi-folder transition can restart the extension host.
// Save before updating workspace folders; resume only in the matching workspace.
const KEY = 'hardwareClaw2.pendingPreviews.v1';
const MAX_AGE = 60 * 60 * 1000;

class PreviewQueue {
  constructor(storage, matchesWorkspace, dispatch, now = Date.now) {
    this.storage = storage;
    this.matchesWorkspace = matchesWorkspace;
    this.dispatch = dispatch;
    this.now = now;
    this.running = new Set();
    this.tail = Promise.resolve();
  }
  entries() {
    const values = this.storage.get(KEY, []);
    return Array.isArray(values) ? values.filter(e => e && typeof e.request === 'string'
      && typeof e.project_dir === 'string' && this.now() - e.saved_at < MAX_AGE) : [];
  }
  change(transform) {
    const operation = this.tail.then(() => this.storage.update(KEY, transform(this.entries())));
    this.tail = operation.catch(() => {});
    return operation;
  }
  async save(event) {
    const entry = {request: event.request, project_dir: event.project_dir, root: event.root, saved_at: this.now()};
    await this.change(entries => [...entries.filter(e => e.request !== entry.request), entry].slice(-10));
    return entry;
  }
  async resume() {
    for (const entry of this.entries()) {
      if (!this.matchesWorkspace(entry) || this.running.has(entry.request)) continue;
      this.running.add(entry.request);
      try {
        await this.dispatch(entry);
        await this.change(entries => entries.filter(e => e.request !== entry.request));
      } finally {
        this.running.delete(entry.request);
      }
    }
  }
}
module.exports = {PreviewQueue};
