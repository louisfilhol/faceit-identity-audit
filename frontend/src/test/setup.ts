// SPDX-License-Identifier: AGPL-3.0-only
import "@testing-library/jest-dom/vitest";

beforeEach(() => {
  // jsdom shares one address and one storage across tests.
  window.history.replaceState(null, "", "/");
  sessionStorage.clear();
  // Not implemented by jsdom.
  window.scrollTo = vi.fn();
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});
