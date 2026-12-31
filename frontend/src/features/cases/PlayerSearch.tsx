// SPDX-License-Identifier: AGPL-3.0-only
import { useId, useState, type FormEvent } from "react";
import { isNotFound } from "@/api/client";
import type { FoundAccount } from "@/api/types";
import { useFindPlayer } from "./queries";

/** Finds one FACEIT player by nickname or profile link. */
export function PlayerSearch({
  label,
  button,
  initial = "",
  onFound,
}: {
  label: string;
  button: string;
  initial?: string;
  onFound: (player: FoundAccount) => void;
}) {
  const id = useId();
  const [text, setText] = useState(initial);
  const [empty, setEmpty] = useState(false);
  const find = useFindPlayer();
  const query = text.trim();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setEmpty(query === "");
    if (query === "" || find.isPending) return;
    find.mutate(query, {
      onSuccess: (player) => {
        setText("");
        onFound(player);
      },
    });
  };

  const error = empty
    ? "Type a nickname or paste a profile link first."
    : isNotFound(find.error)
      ? `No FACEIT player is called “${find.variables}”. Capital letters matter, so copy the nickname exactly or paste the link to their profile.`
      : find.error?.message;

  return (
    <form className="field" onSubmit={submit} noValidate>
      <label htmlFor={id}>{label}</label>
      <div className="field-row">
        <input
          id={id}
          type="text"
          value={text}
          autoCapitalize="none"
          autoCorrect="off"
          autoComplete="off"
          spellCheck={false}
          aria-invalid={Boolean(error)}
          aria-describedby={error ? `${id}-error` : undefined}
          onChange={(event) => {
            setText(event.target.value);
            setEmpty(false);
            find.reset();
          }}
        />
        <button type="submit" className="button" disabled={find.isPending}>
          {find.isPending ? "Searching…" : button}
        </button>
      </div>
      {error ? (
        <p className="field-error" id={`${id}-error`} role="alert">
          {error}
        </p>
      ) : null}
    </form>
  );
}
