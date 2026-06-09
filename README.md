# FIFAriends Production Deployment Guide

FIFAriends is a private FIFA World Cup 2026 prediction application for a
friends-only community. This document explains how to deploy the application
from GitHub to Heroku, use Neon for PostgreSQL, configure Gmail delivery, load
football-data.org data, create the first administrator, and schedule hourly
updates.

Follow the sections in order. The first deployment is easiest when all
credentials are prepared before any code is released.

## 1. Production architecture

The deployed application uses:

- **GitHub** for the source repository;
- **Heroku** for the Django web application and scheduled jobs;
- **Neon** for the PostgreSQL database;
- **Gmail SMTP** for registration and password-recovery email;
- **football-data.org** for World Cup schedules, standings, and results;
- **WhiteNoise** for static files;
- **Gunicorn** as the production web server.

Normal page requests never call football-data.org. The command
`python manage.py refresh_world_cup` updates a database snapshot, and all pages
read that cached snapshot.

## 2. Repository production support

The repository already includes the files required by Heroku:

- `requirements.txt` contains Django, Gunicorn, WhiteNoise, PostgreSQL, and
  other Python dependencies;
- `Procfile` defines:

  ```text
  release: python manage.py migrate --noinput
  web: gunicorn fifariends.wsgi --log-file -
  ```

- the release phase applies database migrations before a new release becomes
  active;
- `fifariends/settings.py` reads production secrets from Heroku config vars;
- `STATIC_ROOT` and WhiteNoise handle collected static assets;
- `dj-database-url` reads Neon from `DATABASE_URL`;
- `psycopg` supplies the PostgreSQL driver.

Do not commit `.env`, database files, API tokens, Gmail App Passwords, or
encryption keys. Heroku receives production values through config vars, not
through `.env`.

## 3. Accounts and tools required

Create or obtain access to:

1. A [GitHub account](https://github.com/).
2. A [Neon account](https://console.neon.tech/).
3. A [Heroku account](https://dashboard.heroku.com/).
4. A Google Account with Gmail and 2-Step Verification.
5. A [football-data.org account](https://www.football-data.org/client/register).

For command-line administration, also install:

- [Git](https://git-scm.com/downloads);
- [Python](https://www.python.org/downloads/);
- the [Heroku CLI](https://devcenter.heroku.com/articles/heroku-cli).

Confirm the local tools:

```powershell
git --version
python --version
heroku --version
```

This guide uses PowerShell commands. On macOS or Linux, the same Python commands
work, but the Python executable may be `python3`.

## 4. Prepare the GitHub repository

The production code must be available in a GitHub repository that the Heroku
account can access.

For an existing repository:

```powershell
git clone <repository-url>
cd FIFAriends
git status
```

Replace `<repository-url>` with the repository's clone URL.

Before deployment:

1. Confirm the intended production branch is pushed to GitHub, normally
   `main`.
2. Confirm `.env` is not tracked:

   ```powershell
   git ls-files .env
   ```

   This command should return no output.

3. Run the tests locally if possible:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   python manage.py test
   python manage.py check
   python manage.py makemigrations --check --dry-run
   ```

4. Commit and push all production changes:

   ```powershell
   git add .
   git commit -m "Prepare production deployment"
   git push origin main
   ```

Use the actual production branch name if it is not `main`.

## 5. Generate permanent application secrets

Generate three independent values locally. Do not reuse one value for another
variable.

### 5.1 Django secret key

```powershell
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

Save the output securely as `DJANGO_SECRET_KEY`.

### 5.2 Field-encryption key

Install the dependencies first if `cryptography` is unavailable:

```powershell
python -m pip install -r requirements.txt
```

Generate the required Fernet key:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Save the output as `FIELD_ENCRYPTION_KEY`.

### 5.3 Blind-index key

Generate a different random value:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

Save the output as `BLIND_INDEX_KEY`.

### 5.4 Key preservation warning

Back up these values in a secure password manager.

- Losing or changing `FIELD_ENCRYPTION_KEY` makes existing encrypted email
  addresses, nicknames, and predictions unreadable.
- Losing or changing `BLIND_INDEX_KEY` breaks email lookup and keyed
  registration-code verification for existing records.
- Changing `DJANGO_SECRET_KEY` invalidates signed Django data and sessions.

Do not regenerate these keys during a routine redeployment.

## 6. Configure Gmail for production email

FIFAriends sends:

- standard-user registration messages;
- first-administrator verification messages;
- password-recovery messages.

Use a dedicated Gmail account where possible.

### 6.1 Enable Google 2-Step Verification

Google App Passwords require 2-Step Verification.

1. Open [Google Account](https://myaccount.google.com/).
2. Select **Security & sign-in**.
3. Under **How you sign in to Google**, enable
   **2-Step Verification**.
4. Complete Google's verification process.

Official instructions:
[Turn on 2-Step Verification](https://support.google.com/accounts/answer/33974).

### 6.2 Create a Gmail App Password

Do not use the Google Account's normal password.

1. Open [Google App Passwords](https://myaccount.google.com/apppasswords).
2. Sign in and complete the second verification step.
3. Enter an app name such as `FIFAriends Heroku`.
4. Select **Create**.
5. Copy the generated 16-character password immediately.

Official instructions:
[Sign in with app passwords](https://support.google.com/accounts/answer/185833).

If App Passwords is unavailable, check whether:

- 2-Step Verification is enabled;
- the account is managed by an organization that disables App Passwords;
- Advanced Protection is enabled;
- 2-Step Verification is configured only with security keys.

Save:

- the full Gmail address;
- the generated App Password without spaces.

Changing the Google Account password normally revokes existing App Passwords.
If that happens, generate a new one and update Heroku.

## 7. Obtain a football-data.org API token

1. Open the official
   [football-data.org registration page](https://www.football-data.org/client/register).
2. Register and accept the provider's terms.
3. Retrieve the API token supplied for the account. The
   [client sign-in page](https://www.football-data.org/client/login) also
   provides token-management options.
4. Confirm that the subscription includes FIFA World Cup access.
5. Save the token securely as `FOOTBALL_DATA_API_TOKEN`.

The application sends the token in the `X-Auth-Token` HTTP header. Never put it
in a URL, template, JavaScript file, or Git commit.

Provider plans and request limits can change. Check
[football-data.org](https://www.football-data.org/) for the current allowance.
The application's hourly caching design avoids API calls on browser refresh.

## 8. Create the Neon PostgreSQL database

Create the database before the Heroku app so `DATABASE_URL` is ready when
Heroku performs its first release.

### 8.1 Create a Neon project

1. Sign in to the [Neon Console](https://console.neon.tech/).
2. Select **New project**.
3. Give the project a recognizable name, such as `FIFAriends Production`.
4. Choose a region close to the intended Heroku app region.
5. Create the project.

Neon creates a default branch, database, and database role. Their generated
names do not need to be changed.

### 8.2 Copy the direct connection string

1. Open the Neon project dashboard.
2. Select **Connect**.
3. Select the production branch, database, and role.
4. Choose the connection-string output.
5. Turn **Connection pooling** off for this deployment.
6. Copy the complete connection string.

It resembles:

```text
postgresql://role:password@ep-example.region.aws.neon.tech/neondb?sslmode=require&channel_binding=require
```

Use the string exactly as supplied. It must include `sslmode=require`.

This project deliberately uses the direct Neon connection string because the
same `DATABASE_URL` is used by the Heroku release phase for Django migrations.
Neon recommends direct connections for ORM migrations. For a small private app,
the direct endpoint and `DATABASE_CONN_MAX_AGE=60` are appropriate.

Official Neon references:

- [Get a Neon connection string](https://neon.com/docs/get-started-with-neon/connect-neon)
- [Neon connection pooling](https://neon.com/docs/connect/connection-pooling)

Store the URL as `DATABASE_URL`. It contains a database password and must remain
secret.

## 9. Create the Heroku application

1. Sign in to the [Heroku Dashboard](https://dashboard.heroku.com/).
2. Select **New** and then **Create new app**.
3. Enter a globally unique app name.
4. Select the region closest to the Neon region and the expected users.
5. Create the app.
6. Select a suitable web dyno plan when Heroku requests one.

Adding the app to a pipeline is optional. A pipeline is useful for separate
staging and production apps, but it is not required for one production app.

Record:

- the Heroku app name, referred to below as `<app-name>`;
- its hostname, normally `<app-name>.herokuapp.com`;
- its origin, normally `https://<app-name>.herokuapp.com`.

## 10. Set Heroku config vars before deployment

Do this before the first deploy because production settings require the
database and security values at startup and release time.

In Heroku:

1. Open the app.
2. Open **Settings**.
3. Find **Config Vars**.
4. Add the following values.

### Required production values

| Config var | Production value |
| --- | --- |
| `DEBUG` | `False` |
| `DJANGO_SECRET_KEY` | Generated in section 5.1 |
| `FIELD_ENCRYPTION_KEY` | Generated in section 5.2 |
| `BLIND_INDEX_KEY` | Generated in section 5.3 |
| `DATABASE_URL` | Direct Neon connection string |
| `DATABASE_CONN_MAX_AGE` | `60` |
| `ALLOWED_HOSTS` | `<app-name>.herokuapp.com` |
| `CSRF_TRUSTED_ORIGINS` | `https://<app-name>.herokuapp.com` |
| `FOOTBALL_DATA_API_TOKEN` | Token from section 7 |
| `FOOTBALL_DATA_SEASON` | `2026` |

Do not include a path or trailing slash in `ALLOWED_HOSTS`. Include `https://`
in `CSRF_TRUSTED_ORIGINS`.

### Gmail values

| Config var | Production value |
| --- | --- |
| `DEFAULT_FROM_EMAIL` | Gmail address used by the app |
| `SERVICE_EMAIL` | Address receiving administrator verification email |
| `EMAIL_BACKEND` | `django.core.mail.backends.smtp.EmailBackend` |
| `EMAIL_HOST` | `smtp.gmail.com` |
| `EMAIL_PORT` | `587` |
| `EMAIL_USE_TLS` | `True` |
| `EMAIL_HOST_USER` | Full Gmail address |
| `EMAIL_HOST_PASSWORD` | Google App Password without spaces |

`SERVICE_EMAIL` may be the same Gmail address or another mailbox controlled by
the administrator.

### Security and logging values

| Config var | Recommended initial value |
| --- | --- |
| `SECURE_SSL_REDIRECT` | `True` |
| `SECURE_HSTS_SECONDS` | `3600` |
| `SECURE_HSTS_INCLUDE_SUBDOMAINS` | `False` |
| `SECURE_HSTS_PRELOAD` | `False` |
| `DJANGO_LOG_LEVEL` | `INFO` |

Start with a modest HSTS duration. Increase it only after confirming that HTTPS
and any future custom domain are configured correctly.

Config vars are production environment variables. They are not copied from
`.env` automatically. Heroku restarts the app when config vars change.

Official reference:
[Heroku config vars](https://devcenter.heroku.com/articles/config-vars).

## 11. Connect Heroku to GitHub

1. Open the Heroku app's **Deploy** tab.
2. Select **GitHub** as the deployment method.
3. Authorize Heroku to access GitHub if requested.
4. Search for and connect the repository.
5. Select the production branch, normally `main`.

GitHub repository administrator access is required to configure automatic
deploys.

Choose one deployment policy:

- **Manual deploys:** recommended initially, because each production release is
  explicitly approved.
- **Automatic deploys:** Heroku deploys every successful push to the selected
  branch. Enable this only after the deployment is stable.

Official reference:
[Heroku GitHub Deploys](https://devcenter.heroku.com/articles/github-integration).

## 12. Perform the first deployment

In the Heroku **Deploy** tab:

1. Find **Manual deploy**.
2. Confirm that the production branch is selected.
3. Select **Deploy Branch**.
4. Watch the build output.

The expected sequence is:

1. Heroku receives the GitHub source.
2. The Python buildpack installs `requirements.txt`.
3. Django static files are collected during the build.
4. The `release` process runs `python manage.py migrate --noinput`.
5. Heroku releases the build.
6. The `web` process starts Gunicorn.

The release must complete successfully. A successful build alone is not enough
if the release migration fails.

Open **Activity** and inspect the build and release logs. Typical successful
messages include migration output and a running `web` process.

## 13. Verify the deployed application

Select **Open app** or visit:

```text
https://<app-name>.herokuapp.com/
```

The unauthenticated request should reach the login page.

Install and authenticate the Heroku CLI if not already done:

```powershell
heroku login
```

Then run:

```powershell
heroku logs --tail --app <app-name>
```

In another terminal, run production checks:

```powershell
heroku run python manage.py check --deploy --app <app-name>
heroku run python manage.py showmigrations --app <app-name>
```

Exit the live log stream with `Ctrl+C`.

## 14. Create the first administrator

The repository includes a custom `createsuperuser` command that creates an
active Django superuser with FIFAriends administrator status.

Run:

```powershell
heroku run python manage.py createsuperuser --app <app-name>
```

Enter:

- the administrator's email address;
- the public nickname;
- a strong password twice.

The password must satisfy the application's validators: at least eight
characters and a mixture of uppercase, lowercase, numeric, and special
characters.

The command stores the email and nickname in encrypted form. Do not use
Django's database editor to insert these values manually.

Alternatively, the first administrator can register through the website and
receive a verification code at `SERVICE_EMAIL`, but the management command is
more direct for initial deployment.

## 15. Load the first World Cup snapshot

Before users visit standings or schedules, run:

```powershell
heroku run python manage.py refresh_world_cup --force --app <app-name>
```

Expected output states that World Cup data was refreshed and gives a timestamp.

If it fails:

1. Confirm `FOOTBALL_DATA_API_TOKEN`.
2. Check the football-data.org plan and request allowance.
3. Review:

   ```powershell
   heroku logs --tail --app <app-name>
   ```

The database snapshot is shared by standings, groups, knockouts, schedules,
pending bids, played bids, and outcomes calculations.

## 16. Configure the hourly Heroku Scheduler job

Only one scheduled data-refresh job is required.

### 16.1 Install Heroku Scheduler

From the Heroku app:

1. Open **Resources** or the app's add-on management area.
2. Search for **Heroku Scheduler**.
3. Add it to the app.
4. Open the Scheduler dashboard.

Heroku Scheduler itself is an add-on, but scheduled executions use one-off
dynos and therefore consume dyno usage.

### 16.2 Add the job

Create a job with:

```text
python manage.py refresh_world_cup
```

Set the frequency to **Every hour** and save it.

Do not add `--force` to the scheduled command. The application should retain
its own refresh protection.

Heroku Scheduler times are displayed in UTC. The selected minute within the
hour is not important, but avoid repeatedly changing the schedule while
testing.

Official reference:
[Heroku Scheduler](https://devcenter.heroku.com/articles/scheduler).

Heroku notes that Scheduler execution is expected but not absolutely
guaranteed. Check the update timestamp in the application and periodically
review job logs.

## 17. Verify the scheduler

After the first scheduled execution:

1. Open the Scheduler dashboard and check **Last run**.
2. Open Heroku logs around that time.
3. Look for output similar to:

   ```text
   World Cup data refreshed at ...
   ```

4. Open a page such as Schedules or Standings and compare its **Updated**
   timestamp.

The UI timestamp records the last successful API refresh, not merely the time
the Scheduler dyno started. If a job runs but the API request fails, the
successful-update timestamp does not advance.

No second hourly job is needed. The one refresh command updates the shared
snapshot used by all competition pages and calculations.

## 18. Test Gmail delivery

Test a flow that sends email, such as password recovery or a controlled test
registration.

If delivery fails:

1. Confirm `EMAIL_BACKEND` is the SMTP backend, not the console backend.
2. Confirm `EMAIL_HOST_USER` is the complete Gmail address.
3. Confirm `EMAIL_HOST_PASSWORD` is the App Password, not the normal password.
4. Remove spaces from the App Password.
5. Check spam and junk folders.
6. Check Heroku logs for SMTP exceptions.
7. Generate a new App Password if the Google Account password changed.

Changing a Heroku config var automatically creates a new release and restarts
the app.

## 19. Custom domain setup

The default `herokuapp.com` domain is sufficient. For a custom domain:

1. Add the custom domain in Heroku **Settings**.
2. Configure the DNS target shown by Heroku at the DNS provider.
3. Wait for DNS and Heroku Automated Certificate Management to become ready.
4. Update `ALLOWED_HOSTS` with both required hostnames, comma-separated.
5. Update `CSRF_TRUSTED_ORIGINS` with complete HTTPS origins, comma-separated.

Example:

```text
ALLOWED_HOSTS=<app-name>.herokuapp.com,example.com,www.example.com
CSRF_TRUSTED_ORIGINS=https://<app-name>.herokuapp.com,https://example.com,https://www.example.com
```

Do not enable HSTS preload until the custom domain and all required subdomains
are permanently HTTPS-only.

## 20. Routine deployment after code changes

For a manual-deploy setup:

```powershell
git checkout main
git pull origin main
git add .
git commit -m "Describe the production change"
git push origin main
```

Then open Heroku **Deploy** and select **Deploy Branch**.

For automatic deploys, pushing the configured branch starts deployment
automatically.

Each successful deployment runs migrations through the `Procfile` release
phase. Do not run migrations manually as a routine extra step unless diagnosing
a failed release.

## 21. Database operations and Neon safety

### View migration state

```powershell
heroku run python manage.py showmigrations --app <app-name>
```

### Run migrations manually when diagnosing

```powershell
heroku run python manage.py migrate --noinput --app <app-name>
```

### Open the Neon SQL Editor

Use the Neon Console's SQL Editor for read-only inspection where possible.
Avoid manually editing encrypted user, nickname, email-hash, or bet fields.

### Backups and recovery

Review the Neon plan's restore window and backup features before accepting real
users. Database recovery does not recover lost Heroku encryption keys, so back
up both the database service and the production secrets.

Never replace `DATABASE_URL` with a newly created empty Neon project unless a
new database is intended.

## 22. Monitoring and troubleshooting

### Application logs

```powershell
heroku logs --tail --app <app-name>
```

### Process status

```powershell
heroku ps --app <app-name>
```

### Recent releases

```powershell
heroku releases --app <app-name>
```

### Restart the web process

```powershell
heroku restart --app <app-name>
```

### `Application error` or H10

Check logs. Common causes are:

- a missing required config var;
- an invalid `FIELD_ENCRYPTION_KEY`;
- an unreachable or malformed `DATABASE_URL`;
- a failed Gunicorn import;
- a release migration failure.

### `DisallowedHost`

Set `ALLOWED_HOSTS` to the hostname only, without `https://` or a path.

### CSRF verification failure

Set `CSRF_TRUSTED_ORIGINS` to the exact HTTPS origin, including `https://`.

### Database connection failure

- copy the Neon URL again from **Connect**;
- confirm connection pooling is off;
- confirm `sslmode=require` is present;
- confirm the Neon project and compute are active;
- check [Neon connection troubleshooting](https://neon.com/docs/connect/connection-errors).

### Static files missing

Inspect the Heroku build log for `collectstatic` errors. Do not set
`DISABLE_COLLECTSTATIC=1`; the application expects WhiteNoise's collected
assets.

### Release phase has no success indicator

Open the release details in Heroku **Activity**. A build can succeed while the
release migration fails. Resolve the migration or database error and deploy
again.

### Pages show an old update timestamp

Check:

1. Scheduler **Last run**.
2. The scheduled command is exactly
   `python manage.py refresh_world_cup`.
3. Heroku logs for football-data.org errors.
4. The football API token and request allowance.

The timestamp changes only after a successful refresh.

## 23. Rollback

Heroku keeps a release history. If a new release fails after deployment:

```powershell
heroku releases --app <app-name>
heroku rollback <release-version> --app <app-name>
```

Example:

```powershell
heroku rollback v42 --app <app-name>
```

A code rollback does not automatically reverse a database migration. Review
the migration before rolling back code that changed the schema.

## 24. Production checklist

Before inviting users, confirm:

- [ ] Production branch is pushed to GitHub.
- [ ] `.env` and secrets are not tracked.
- [ ] Neon project exists and uses a direct SSL connection string.
- [ ] All required Heroku config vars are set.
- [ ] `DEBUG=False`.
- [ ] `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` match the deployed domain.
- [ ] Build and release phases both succeeded.
- [ ] Database migrations are applied.
- [ ] Web dyno is running.
- [ ] First administrator exists.
- [ ] Gmail delivery works.
- [ ] Initial World Cup refresh succeeded.
- [ ] One hourly Scheduler job exists.
- [ ] Scheduler output and UI update timestamps were verified.
- [ ] Encryption keys are backed up securely.
- [ ] Neon recovery and billing settings were reviewed.
- [ ] Heroku dyno plan and usage limits were reviewed.

## 25. Security rules

- Never commit or share Heroku config vars.
- Never paste production secrets into source code, issues, screenshots, or
  logs.
- Use different values for all cryptographic keys.
- Restrict access to GitHub, Heroku, Neon, Gmail, and football-data.org.
- Enable multi-factor authentication for every service that supports it.
- Revoke leaked Gmail App Passwords and API tokens immediately.
- Plan a data migration before rotating encryption or blind-index keys.
- Remember that Heroku dyno filesystems are ephemeral; permanent data belongs
  in Neon, not in files created on a dyno.
