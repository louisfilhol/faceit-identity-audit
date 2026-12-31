// SPDX-License-Identifier: AGPL-3.0-only

/** Attribution required by the licence of the clips (clips/clips.json). */
export function ClipCredit() {
  return (
    <p className="soft clip-credit">
      These voices are people reading audiobooks, from{" "}
      <a href="https://www.openslr.org/12">LibriSpeech</a> by V. Panayotov, G.
      Chen, D. Povey and S. Khudanpur (
      <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>).
      They were shortened, made noisier and compressed to sound like voice chat.
      The app really compared the voices you can play.
    </p>
  );
}
