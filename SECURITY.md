# Security Policy

This project processes player relationship data, game demos, and biometric voice
embeddings. Please handle reports and reproductions with particular care.

## Reporting a vulnerability privately

Do **not** open a public issue or upload real player data. Use GitHub's
**Report a vulnerability** button on the repository's Security tab (private
vulnerability reporting) once the repository is published. If that channel is
not enabled, contact the maintainer through the private contact method on their
GitHub profile and request a secure reporting channel before sending details.

Include the affected version or commit, impact, minimal reproduction using
synthetic data, and any suggested mitigation. Remove tokens, webhook URLs,
cookies, demos, voices, usernames, and database contents from logs and captures.

You should receive an acknowledgement within 7 days and a status update within
14 days. Please allow time for a fix and coordinated disclosure.

## Local server protections

The web server has no login. It is meant for one person on one machine, so
`./run.sh` listens on `127.0.0.1` only. Two checks (`web/security.py`) also stop
web pages open in the same browser from using it:

- A request whose `Host` header is not `127.0.0.1`, `localhost`, or `[::1]` (any
  port) gets a 400. This blocks DNS rebinding.
- A request that can change state (anything but `GET`, `HEAD`, `OPTIONS`) gets a
  403 when its `Origin` differs from `Host`, or, without `Origin`, when
  `Sec-Fetch-Site` says it comes from another site. This blocks cross-site
  request forgery. Tools such as `curl` send neither header and keep working.

To reach the server through another name, list that name explicitly, without a
port and separated by commas:

```bash
EXTRA_ALLOWED_HOSTS=mybox.lan ./run.sh --host 0.0.0.0
```

This gives everyone who can reach that address full access, including the
Discord webhook and the voice data. Only do it on a network you trust.

## Supported versions

Until tagged releases exist, only the latest revision of the default branch is
supported. Rotate any credential that may have been exposed; deleting it from a
working tree is not sufficient once it has entered Git history.
