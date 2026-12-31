// SPDX-License-Identifier: AGPL-3.0-only
/** Request and response types of the FastAPI backend, written against the
 * routers in `web/routers/`. Keep both sides in sync. Dates are ISO 8601 UTC
 * strings; values the server does not know are null, never guessed. */

export interface Health {
  status: string;
  friends_configured: boolean;
  voice_available: boolean;
  /** One sentence when demos can't be analysed on this computer. Servers
   * older than this field leave it out. */
  voice_problem?: string | null;
}

// ---------------------------------------------------------------- voice

export interface Demo {
  demo_id: number;
  /** Original file name. */
  name: string;
  created_at: string;
  speaker_count: number;
}

export interface Speaker {
  steamid: string;
  nickname: string | null;
  speech_sec: number;
  /** False when the player talked too little to be compared. */
  usable: boolean;
  has_clip: boolean;
}

export interface DemoSpeakers {
  demo_id: number;
  name: string;
  speakers: Speaker[];
}

/** One player in one demo. */
export interface VoiceRef {
  demo_id: number;
  steamid: string;
}

export type Verdict = "same" | "different" | "unclear";
export type Confidence = "low" | "medium" | "high";

export type ComparisonWarning =
  | "single_recording"
  | "short_speech"
  | "same_match"
  | "same_account"
  | "recordings_disagree";

export interface ComparedVoice extends VoiceRef {
  demo_name: string;
  nickname: string | null;
  speech_sec: number;
  has_clip: boolean;
  /** How many stored demos of this player were used. */
  recordings: number;
}

export interface Comparison {
  a: ComparedVoice;
  b: ComparedVoice;
  verdict: Verdict;
  confidence: Confidence;
  /** 0 to 1. Below 0.4 is "different", above 0.6 is "same". */
  position: number;
  score: number;
  warnings: ComparisonWarning[];
  details: {
    /** One score per pair of demos. */
    pair_scores: number[];
    /** Share of pairs that point the same way, 0 to 1. */
    agreement: number;
    compared_speech_sec: number;
    different_below: number;
    same_from: number;
    preprocessing: string[];
  };
}

export interface CloseVoice {
  steamid: string;
  nickname: string | null;
  speech_sec: number;
  has_clip: boolean;
  verdict: Verdict;
  position: number;
  score: number;
}

export type IngestJobStatus = "queued" | "running" | "completed" | "failed";

export interface IngestAccepted {
  job_id: string;
}

export interface IngestJob {
  job_id: string;
  status: IngestJobStatus;
  result: { demo_id: number } | null;
  error: string | null;
  progress: {
    phase: string;
    current: number;
    total: number;
    percent: number;
    players: { nickname?: string | null; status?: string }[];
  };
}

/** A player removed from voice analysis. */
export interface RemovedPlayer {
  steamid: string;
  opted_out_at: string;
}

// ---------------------------------------------------------------- ban cases

/** A FACEIT account, as shown next to an avatar. */
export interface Account {
  guid: string;
  nickname: string;
  avatar: string | null;
}

export interface FoundAccount extends Account {
  country: string | null;
  steamid: string | null;
  created_at: string | null;
}

export interface CaseSummary {
  id: number;
  banned: Account;
  /** Day of the ban, YYYY-MM-DD. */
  since: string;
  watched_count: number;
  suspect_count: number;
  last_checked: string | null;
}

export interface WatchedAccount extends Account {
  friend_count: number | null;
  last_checked: string | null;
  error: string | null;
}

export interface SuspectLink {
  guid: string;
  nickname: string;
  seen_at: string;
  /** Already a friend the first time the list was read. */
  was_there_at_first_check: boolean;
}

export interface Suspect extends Account {
  steamid: string | null;
  account_created_at: string | null;
  created_after_ban: boolean | null;
  added_by: SuspectLink[];
  added_by_count: number;
  dismissed: boolean;
}

export interface BanCase {
  id: number;
  banned: Account & { steamid: string | null };
  since: string;
  last_checked: string | null;
  watched: WatchedAccount[];
  /** Most likely first. */
  suspects: Suspect[];
}

export interface NewCase {
  banned_guid: string;
  since: string;
  watched_guids: string[];
}

// ---------------------------------------------------------------- settings

export interface CheckSchedule {
  enabled: boolean;
  interval_minutes: number;
}

export interface FriendsStatus {
  has_webhook: boolean;
  scheduler: CheckSchedule & {
    running: boolean;
    last_error: string | null;
  };
}

/** config.json of friends-monitor. Keys the app does not edit are sent back
 * unchanged. */
export interface FriendsConfig {
  discord_webhook: string;
  discord_ping: string;
  accounts: Record<string, unknown>[];
  _used_file: string;
}
