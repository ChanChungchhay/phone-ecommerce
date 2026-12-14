import { defineConfig } from 'vitest/config';

// Unit tests for pure logic (permissions, formatting, error text). They run in Node, without a browser.
export default defineConfig({
  test: { include: ['src/**/*.test.ts'], environment: 'node' },
});
