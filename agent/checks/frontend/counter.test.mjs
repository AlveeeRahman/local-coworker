import assert from 'node:assert/strict';
import { test } from 'node:test';
import { next } from './counter.mjs';

test('increment adds one', () => {
  assert.equal(next(0), 1);
  assert.equal(next(7), 8);
});
