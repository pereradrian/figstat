# Running a shared server

One person needs no server: `figstat` is enough. For a group, run FigStat on one computer; the others only need a browser.

## Accounts

```
figstat user add ana@example.org --name "Ana"
figstat user list
figstat user password ana@example.org
figstat user disable ana@example.org
figstat user enable ana@example.org
figstat user delete ana@example.org
```

`add` and `password` print a random password. The person changes it in FigStat under **Account**. Disabling or deleting an account ends its sessions at once and keeps its project files.

Passwords are stored as scrypt hashes. After 10 attempts in 15 minutes an address has to wait.

## Start it

```
figstat --data /srv/figstat serve --host 127.0.0.1 --port 8780
```

With Docker:

```
docker build -t figstat .
docker run -d --name figstat -p 127.0.0.1:8780:8780 -v figstat-data:/data -e FIGSTAT_SECURE=1 figstat
docker exec figstat figstat user add ana@example.org
```

## HTTPS

The server speaks plain HTTP. Put an HTTPS proxy in front before opening it to a network, and never expose port 8780 directly. With Caddy:

```
figstat.example.org {
    reverse_proxy 127.0.0.1:8780
}
```

Set `FIGSTAT_SECURE=1` (session cookies are then sent only over HTTPS) and `FIGSTAT_BASE_URL=https://figstat.example.org`. Behind a proxy all visitors share the proxy's address, so the limit of 40 sign-in attempts per address in 15 minutes applies to everybody together.

## Other ways to sign in (optional)

Create `config.json` in the data folder. Configure any part; the sign-in page shows only what is configured. An account must exist for the address in every case.

```json
{
  "base_url": "https://figstat.example.org",
  "providers": {
    "google":    {"client_id": "…", "client_secret": "…"},
    "microsoft": {"tenant": "contoso.onmicrosoft.com", "client_id": "…", "client_secret": "…"}
  },
  "smtp": {"host": "smtp.example.org", "port": 587, "security": "starttls", "user": "figstat@example.org", "password": "…", "from": "FigStat <figstat@example.org>"}
}
```

- **Google**: create an OAuth client of type *Web application* with the redirect address `<base_url>/auth/callback/google`.
- **Microsoft Entra ID**: register a *single tenant* application with the redirect address `<base_url>/auth/callback/microsoft`. The tenants `common`, `organizations` and `consumers` are refused, because another tenant's administrator could then claim any e-mail address.
- **E-mailed link**: needs `smtp`. A link works once, for 15 minutes.

Google and Microsoft sign-in are tested against a simulated provider only. Please report how the real ones behave.

`"dev_login": true` allows sign-in without a password from the same computer, for development. Do not use it on a real server.

## Demo

Set `FIGSTAT_DEMO_USER` and `FIGSTAT_DEMO_PASSWORD` to offer a demo. Visitors work on private copies of example projects and nothing is saved.

## Data and backups

```
config.json             secrets of the sign-in providers: restrict who can read it
accounts.json           accounts and password hashes
users/<email>/*.pzfx    projects, saved after every change
```

Back up the whole folder. Sessions live in memory, so a restart signs everybody out. Uploads are limited to 50 MB. FigStat sends no telemetry; it only contacts the sign-in providers and the mail server you configure.
