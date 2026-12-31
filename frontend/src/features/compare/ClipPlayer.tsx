// SPDX-License-Identifier: AGPL-3.0-only
import { useEffect, useRef, useState } from "react";
import { Pause, Play } from "lucide-react";
import { clipUrl } from "@/api/voice";
import type { ComparedVoice } from "@/api/types";
import { isDemoMode } from "@/demo/demoMode";
import { nameOf } from "./playerName";
import type { Side } from "./selection";
import { useWaveform } from "./waveform";

/** The clip being played: starting one stops the other. */
let playing: HTMLAudioElement | null = null;

export function ClipPlayer({
  voice,
  side,
}: {
  voice: ComparedVoice;
  side: Side;
}) {
  const audioRef = useRef<HTMLAudioElement>(null);
  const [isPlaying, setPlaying] = useState(false);
  const [failed, setFailed] = useState(false);
  const [progress, setProgress] = useState(0);
  const url = voice.has_clip ? clipUrl(voice) : null;
  const bars = useWaveform(url);
  const name = nameOf(voice);

  // timeupdate fires about four times a second, too few for a smooth line.
  useEffect(() => {
    if (!isPlaying) return;
    let frame = requestAnimationFrame(function follow() {
      const audio = audioRef.current;
      if (audio?.duration) setProgress(audio.currentTime / audio.duration);
      frame = requestAnimationFrame(follow);
    });
    return () => cancelAnimationFrame(frame);
  }, [isPlaying]);

  const toggle = () => {
    const audio = audioRef.current;
    if (!audio) return;
    if (isPlaying) {
      audio.pause();
      return;
    }
    playing?.pause();
    playing = audio;
    audio.play().catch(() => setFailed(true));
  };

  return (
    <div className={`clip ${side === 1 ? "blue" : "gold"}`}>
      {url && !failed ? (
        <button
          type="button"
          className="play"
          aria-label={isPlaying ? `Pause ${name}` : `Play ${name}`}
          onClick={toggle}
        >
          {isPlaying ? (
            <Pause fill="currentColor" aria-hidden="true" />
          ) : (
            <Play fill="currentColor" aria-hidden="true" />
          )}
        </button>
      ) : null}
      <div className="clip-text">
        <p className="clip-name">{name}</p>
        <p className="soft">
          {url === null
            ? isDemoMode()
              ? "This sample player has no recording."
              : "There is no clip to play for this player."
            : failed
              ? "This clip could not be played."
              : `The clearest seconds of demo ${side}`}
        </p>
      </div>
      {bars && !failed ? (
        <div className="waveform" aria-hidden="true">
          {bars.map((level, i) => (
            <i
              key={i}
              className={i / bars.length < progress ? "played" : ""}
              style={{ height: `${Math.max(6, level * 100)}%` }}
            />
          ))}
        </div>
      ) : null}
      {url ? (
        <audio
          ref={audioRef}
          src={url}
          preload="none"
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onEnded={() => {
            setPlaying(false);
            setProgress(0);
          }}
          onError={() => setFailed(true)}
        />
      ) : null}
    </div>
  );
}
