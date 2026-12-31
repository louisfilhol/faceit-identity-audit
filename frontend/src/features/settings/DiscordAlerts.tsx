// SPDX-License-Identifier: AGPL-3.0-only
import { useState, type FormEvent } from "react";
import { Loading } from "@/components/Loading";
import { LoadError } from "@/components/LoadError";
import type { FriendsConfig } from "@/api/types";
import { useFriendsConfig, useSaveDiscord } from "./queries";

const WEBHOOK =
  /^https:\/\/(\w+\.)?discord(app)?\.com\/api\/webhooks\/\d+\/\S+$/;

export function DiscordAlerts() {
  const config = useFriendsConfig();
  return (
    <section>
      <h2>Discord alerts</h2>
      <p>
        Get a Discord message when a case has a new account to check, or when
        one becomes more likely.
      </p>
      {config.isError ? (
        <LoadError
          title="This setting could not be loaded"
          error={config.error}
          onRetry={() => void config.refetch()}
        />
      ) : config.isPending ? (
        <Loading>Loading…</Loading>
      ) : (
        <DiscordForm config={config.data} />
      )}
    </section>
  );
}

function DiscordForm({ config }: { config: FriendsConfig }) {
  // Until something is saved, the server answers with the example file and its
  // placeholder link.
  const saved = WEBHOOK.test(config.discord_webhook)
    ? config.discord_webhook
    : "";
  const [link, setLink] = useState(saved);
  const [ping, setPing] = useState(config.discord_ping);
  const [invalid, setInvalid] = useState(false);
  const save = useSaveDiscord(config);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const webhook = link.trim();
    const isValid = webhook === "" || WEBHOOK.test(webhook);
    setInvalid(!isValid);
    if (!isValid) return;
    save.mutate({ discord_webhook: webhook, discord_ping: ping.trim() });
  };

  return (
    <form onSubmit={submit} noValidate>
      <div className="field">
        <label htmlFor="discord-link">Discord webhook link</label>
        <input
          id="discord-link"
          type="url"
          value={link}
          placeholder="https://discord.com/api/webhooks/…"
          autoComplete="off"
          spellCheck={false}
          aria-invalid={invalid}
          aria-describedby="discord-link-hint"
          onChange={(event) => {
            setLink(event.target.value);
            setInvalid(false);
            save.reset();
          }}
        />
        {invalid ? (
          <p className="field-error" role="alert">
            This isn’t a Discord webhook link. It starts with
            https://discord.com/api/webhooks/
          </p>
        ) : null}
        <p className="soft" id="discord-link-hint">
          In Discord, open the settings of a channel, then Integrations, then
          Webhooks. Create one and copy its link. Leave this empty to stop the
          alerts.
        </p>
      </div>
      <div className="field">
        <label htmlFor="discord-ping">Who to mention (optional)</label>
        <input
          id="discord-ping"
          type="text"
          value={ping}
          placeholder="<@123456789>"
          autoComplete="off"
          spellCheck={false}
          aria-describedby="discord-ping-hint"
          onChange={(event) => {
            setPing(event.target.value);
            save.reset();
          }}
        />
        <p className="soft" id="discord-ping-hint">
          Your Discord user number between &lt;@ and &gt;. Turn on Developer
          Mode in Discord, right-click your name, and choose Copy User ID.
        </p>
      </div>
      <div className="actions">
        <button type="submit" className="button" disabled={save.isPending}>
          {save.isPending ? "Saving…" : "Save"}
        </button>
        {save.isError ? (
          <p className="field-error" role="alert">
            This was not saved. {save.error.message}
          </p>
        ) : save.isSuccess ? (
          <p role="status">
            {link.trim() ? "Saved. Alerts are on." : "Saved. Alerts are off."}
          </p>
        ) : null}
      </div>
    </form>
  );
}
