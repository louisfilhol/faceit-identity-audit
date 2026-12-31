// SPDX-License-Identifier: AGPL-3.0-only
/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** "1" builds a bundle that is always in demo mode (static hosting). */
  readonly VITE_DEMO_ONLY?: string;
}
