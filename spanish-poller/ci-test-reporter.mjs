import { tap } from 'node:test/reporters';

export default async function* report(source) {
  let passed = 0;
  async function* observe() {
    for await (const event of source) {
      // Node can count an empty test file as one passing placeholder in the
      // aggregate summary. Only a child summary can attest to real cases.
      if (event.type === 'test:summary' && event.data.file) {
        passed += event.data.counts.passed;
      }
      yield event;
    }
  }
  yield* tap(observe());
  if (passed === 0) {
    process.exitCode = 1;
    yield '# ERROR: no spanish-poller test cases passed\n';
  }
}
