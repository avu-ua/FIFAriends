# FIFAriends

FIFAriends is a private FIFA World Cup 2026 prediction application for a
friends-only community. It includes:

- account registration and administrator approval;
- encrypted email addresses, nicknames, and score predictions;
- English and Ukrainian interfaces;
- World Cup groups, knockout fixtures, schedules, and rankings;
- betting, pending bids, completed outcomes, and points calculations;
- hourly football data updates from football-data.org;
- administrator exports and manual data refresh controls.

This guide explains how to run the project locally from a fresh clone.

## 1. Prerequisites

Install the following software before cloning the repository:

- [Git](https://git-scm.com/downloads);
- [Python 3.14](https://www.python.org/downloads/) (the version declared in
  `runtime.txt`);
- `pip`, which is normally installed with Python.

On Windows, select **Add Python to PATH** in the Python installer. Confirm the
installation in PowerShell:

```powershell
python --version
python -m pip --version
git --version
```

On some Windows installations the Python command is `py` instead of `python`.
In that case, replace `python` with `py` in the commands below.

### Optional: GNU gettext

GNU gettext is only required when editing translation source strings and
running `compilemessages`. It is not required merely to run the application
because the compiled Ukrainian catalog is committed to the repository.

## 2. Clone the repository

```powershell
git clone <repository-url>
cd FIFAriends
```

Replace `<repository-url>` with the repository's GitHub clone URL.

## 3. Create and activate a virtual environment

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks the activation script, allow locally created scripts for
your Windows account and try again:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
.\.venv\Scripts\Activate.ps1
```

### Windows Command Prompt

```bat
python -m venv .venv
.venv\Scripts\activate.bat
```

### macOS or Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
```

When activated, the terminal prompt normally starts with `(.venv)`.

## 4. Install dependencies

Upgrade pip and install the pinned project dependencies:

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## 5. Create the local environment file

The application reads configuration from `.env` in the repository root.
Create it from the provided template.

### Windows PowerShell

```powershell
Copy-Item .env.example .env
```

### macOS or Linux

```bash
cp .env.example .env
```

The `.env` file is excluded by `.gitignore`. Never commit it or send its
contents to another person.

## 6. Generate the application secrets

Generate three independent values. Run each command separately and place its
output into the matching `.env` variable without quotation marks.

### Django secret key

```powershell
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

Store the output as:

```dotenv
DJANGO_SECRET_KEY=generated-value
```

### Field encryption key

This must be a valid Fernet key:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Store the output as:

```dotenv
FIELD_ENCRYPTION_KEY=generated-value
```

### Blind-index key

Generate a separate value rather than reusing the Django secret:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

Store the output as:

```dotenv
BLIND_INDEX_KEY=generated-value
```

### Important key warning

Keep all three values stable and backed up securely.

- Changing `FIELD_ENCRYPTION_KEY` makes existing encrypted emails, nicknames,
  and predictions unreadable.
- Changing `BLIND_INDEX_KEY` breaks email lookup and registration-code
  verification for existing records.
- Changing `DJANGO_SECRET_KEY` invalidates signed Django data and sessions.

Do not regenerate these values after creating real local data unless you also
intend to discard and recreate the database.

## 7. Configure basic local settings

For ordinary local development, use:

```dotenv
DEBUG=True
ALLOWED_HOSTS=127.0.0.1,localhost
CSRF_TRUSTED_ORIGINS=
SECURE_SSL_REDIRECT=False
```

`CSRF_TRUSTED_ORIGINS` can remain empty when accessing the site through
`http://127.0.0.1:8000` or `http://localhost:8000`.

If you deliberately use another origin, add the full origin including its
scheme and port, for example:

```dotenv
CSRF_TRUSTED_ORIGINS=http://192.168.1.25:8000
```

Add the corresponding hostname or IP address to `ALLOWED_HOSTS` as well.

## 8. Configure email

FIFAriends sends:

- a registration code to a standard user's email address;
- the first administrator verification code to `SERVICE_EMAIL`;
- password-recovery messages to the user's email address.

There are two local email options.

### Option A: print emails in the terminal

This is the recommended initial setup. Keep:

```dotenv
DEFAULT_FROM_EMAIL=webmaster@localhost
SERVICE_EMAIL=admin@example.com
EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=
EMAIL_HOST_PASSWORD=
```

No message is sent over the internet. Django prints each email, including its
verification code, in the terminal running `runserver`.

### Option B: send email through Gmail SMTP

Do not put your normal Google Account password into `.env`. Gmail SMTP requires
a Google **App Password**.

#### 8.1 Create or choose a Google Account

Use a Gmail account dedicated to the application where possible. Make sure its
recovery email and telephone number are current.

#### 8.2 Turn on 2-Step Verification

App Passwords are available only after 2-Step Verification is enabled.

1. Open [Google Account](https://myaccount.google.com/).
2. Select **Security & sign-in**.
3. Under **How you sign in to Google**, select **Turn on 2-Step Verification**.
4. Complete Google's setup instructions.

Google's current instructions are available at
[Turn on 2-Step Verification](https://support.google.com/accounts/answer/33974).

#### 8.3 Generate an App Password

1. Open [Google App Passwords](https://myaccount.google.com/apppasswords).
2. Sign in and complete the second verification step if requested.
3. Enter an app name such as `FIFAriends local`.
4. Select **Create**.
5. Copy the generated 16-character password immediately. Google shows it only
   once.

Google documents the process at
[Sign in with app passwords](https://support.google.com/accounts/answer/185833).

If the App Passwords option is unavailable, common reasons include:

- 2-Step Verification is not enabled;
- the account belongs to a managed work or school organization;
- Advanced Protection is enabled;
- 2-Step Verification is configured only with security keys.

#### 8.4 Add Gmail settings to `.env`

Replace the example address with the Gmail address used to generate the App
Password:

```dotenv
DEFAULT_FROM_EMAIL=your-address@gmail.com
SERVICE_EMAIL=your-address@gmail.com
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=your-address@gmail.com
EMAIL_HOST_PASSWORD=your-16-character-app-password
```

Enter the App Password without spaces. `SERVICE_EMAIL` is where the initial
administrator verification code is sent; it may be a different address.

If the Google Account password is changed later, Google normally revokes its
App Passwords. Generate a new App Password and update `.env`.

## 9. Obtain a football-data.org API token

World Cup schedules, results, standings, and outcome calculations use the
football-data.org v4 API.

1. Open the official
   [football-data.org registration page](https://www.football-data.org/client/register).
2. Create an account and accept the service terms.
3. Retrieve the API token supplied for the account. If necessary, use the
   token-resend option on the
   [football-data.org sign-in page](https://www.football-data.org/client/login).
4. Confirm that the selected subscription includes the FIFA World Cup
   competition.
5. Put the token in `.env`:

```dotenv
FOOTBALL_DATA_API_TOKEN=your-api-token
FOOTBALL_DATA_SEASON=2026
```

The API authenticates requests through the `X-Auth-Token` header. The
application supplies this header automatically; never put the token into
templates, JavaScript, or a URL.

The free tier currently advertises access to 12 competitions and 10 calls per
minute. Check the provider's current limits and terms because they may change.
The app caches API data in the database so normal page requests do not call the
provider.

## 10. Example completed `.env`

The values below are illustrative placeholders, not usable secrets:

```dotenv
DJANGO_SECRET_KEY=replace-with-generated-django-key
DEBUG=True
ALLOWED_HOSTS=127.0.0.1,localhost
CSRF_TRUSTED_ORIGINS=

FIELD_ENCRYPTION_KEY=replace-with-generated-fernet-key
BLIND_INDEX_KEY=replace-with-generated-blind-index-key

DEFAULT_FROM_EMAIL=webmaster@localhost
SERVICE_EMAIL=admin@example.com
EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=
EMAIL_HOST_PASSWORD=

FOOTBALL_DATA_API_TOKEN=replace-with-football-data-token
FOOTBALL_DATA_SEASON=2026
SECURE_SSL_REDIRECT=False
```

## 11. Create the local database

Local development uses SQLite. Apply all migrations:

```powershell
python manage.py migrate
```

This creates `db.sqlite3` in the repository root. The file is ignored by Git.

When pulling future code changes, run `python manage.py migrate` again in case
new migrations were added.

## 12. Load the initial World Cup data

With `FOOTBALL_DATA_API_TOKEN` configured, populate the cached snapshot:

```powershell
python manage.py refresh_world_cup
```

The command fetches World Cup data and stores it in SQLite. Web requests read
this cached snapshot and do not contact football-data.org directly.

To bypass the application's one-hour refresh guard during development:

```powershell
python manage.py refresh_world_cup --force
```

Use `--force` sparingly because the provider still applies its own request
limits.

If the API does not supply a venue, the app uses
`tournament/data/world_cup_2026_venues.json`. API venue data always takes
precedence over this fallback.

## 13. Start the development server

```powershell
python manage.py runserver
```

Open either:

- [http://127.0.0.1:8000/](http://127.0.0.1:8000/)
- [http://localhost:8000/](http://localhost:8000/)

Stop the server with `Ctrl+C`.

## 14. Register the first administrator

The application creates its administrator through the normal registration
flow rather than Django's `/django-admin/` interface.

1. Open the application.
2. Continue from the login page to account creation.
3. Read and accept the terms.
4. Select the administrator account type.
5. Complete the registration form.
6. Obtain the verification code:
   - from the runserver terminal when using the console email backend; or
   - from the `SERVICE_EMAIL` inbox when using Gmail SMTP.
7. Enter the code before its 15-minute expiry.

After the first administrator exists, subsequent users register as standard
users and require administrator approval.

## 15. Run tests

Run the complete test suite:

```powershell
python manage.py test
```

Also run Django's configuration check:

```powershell
python manage.py check
```

Check that model changes have an accompanying migration:

```powershell
python manage.py makemigrations --check --dry-run
```

## 16. Ukrainian translations

English source strings are translated through
`locale/uk/LC_MESSAGES/django.po`. After editing translation source, compile
the catalog:

```powershell
python manage.py compilemessages -l uk
```

This command requires GNU gettext. Commit both `django.po` and the generated
`django.mo`.

## 17. Static files

Django serves static files automatically while `DEBUG=True`. To test the
production-style collection process locally:

```powershell
python manage.py collectstatic --noinput
```

Collected output is written to `staticfiles/`, which is ignored by Git.

## 18. Reset local development data

To start again with a completely empty local database:

1. Stop the development server.
2. Delete `db.sqlite3`.
3. Run:

```powershell
python manage.py migrate
python manage.py refresh_world_cup
```

Deleting `db.sqlite3` permanently removes local users, bets, cached match data,
and administrator records.

## 19. Common problems

### `FIELD_ENCRYPTION_KEY must be a valid Fernet key`

Generate the key with the exact Fernet command in section 6. Do not use a
general random string for this variable.

### Existing values display as `[encrypted]`

The current `FIELD_ENCRYPTION_KEY` does not match the key used when those
records were created. Restore the original key or recreate the local database.

### Gmail reports an invalid username or password

- confirm `EMAIL_HOST_USER` is the complete Gmail address;
- use an App Password, not the normal account password;
- confirm 2-Step Verification remains enabled;
- remove spaces from the displayed 16-character App Password;
- generate a new App Password if the Google Account password changed.

### No email arrives

Check `EMAIL_BACKEND`. With the console backend, email is intentionally printed
in the terminal and is not delivered to an inbox.

### `FOOTBALL_DATA_API_TOKEN is not configured`

Add the token to `.env`, save the file, and restart `runserver` before running
the refresh command again.

### Football data is not changing after page refresh

This is intentional. Browser requests use the database snapshot. Run
`python manage.py refresh_world_cup` or use the administrator's **Update data**
card when eligible.

### `DisallowedHost`

Add the hostname or IP address being used to `ALLOWED_HOSTS`.

### CSRF verification fails from another device

Add the exact origin, including `http://` or `https://` and any nonstandard
port, to `CSRF_TRUSTED_ORIGINS`, then restart Django.

## 20. Security notes

- Never commit `.env`, API tokens, App Passwords, or encryption keys.
- Never reuse one generated secret for multiple variables.
- Back up production secrets separately from the source repository.
- Treat a leaked `FIELD_ENCRYPTION_KEY`, `BLIND_INDEX_KEY`, Gmail App Password,
  or football-data.org token as compromised and revoke or rotate it carefully.
- Remember that rotating encryption or blind-index keys requires a planned data
  migration; simply replacing them makes existing records inaccessible.
