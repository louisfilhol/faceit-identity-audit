// SPDX-License-Identifier: AGPL-3.0-only
import { sampleDemo } from "./story";

/** Stands for the demo a visitor adds. Its content is in story.ts. */
export function sampleDemoFile(): File {
  return new File([], sampleDemo.demo.name);
}
