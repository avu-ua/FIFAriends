# FIFAkumpels

Private FIFA World Cup 2026 prediction app. This milestone implements encrypted
identity storage, two-stage registration, administrator approval, login,
password recovery, password changes, and a responsive placeholder home page.

## Local setup

1. Create and activate a virtual environment.
2. Install dependencies with `pip install -r requirements.txt`.
3. Copy `.env.example` to `.env` and replace all placeholder secrets.
4. Run `python manage.py migrate`.
5. Start the app with `python manage.py runserver`.

Development defaults to SQLite and console email. To send real email, set
`EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend` and configure the
Gmail app password in `.env`.

## World Cup data

Set `FOOTBALL_DATA_API_TOKEN` in `.env` to a football-data.org v4 API token.
The hourly refresh command requests `WC` matches for season `2026` and stores
the response in the database. Web page requests only read that stored snapshot
and never contact football-data.org directly.

Schedule venues fall back to `tournament/data/world_cup_2026_venues.json`,
generated from `FIFA_World_Cup_2026_match_schedule.xlsx`, which was prepared
from FIFA's official published schedule. A venue supplied by football-data.org
always takes precedence over this fallback.

For production, schedule the following command to run hourly (for example with
Heroku Scheduler):

`python manage.py refresh_world_cup`

Bet reminder emails use the cached snapshot and require a separate scheduled
command:

`python manage.py send_bet_reminders`

Run the reminder command every 10 minutes. It does not contact
football-data.org. Set `APP_BASE_URL` to the deployed HTTPS origin so links in
the emails point to the correct website.

## Data protection

Email addresses and nicknames are encrypted before database storage. Email
lookup uses a keyed, non-reversible blind index. Registration codes and
passwords are stored as keyed digests or Django password hashes rather than
reversible plaintext. Keep `FIELD_ENCRYPTION_KEY`, `BLIND_INDEX_KEY`, and
`DJANGO_SECRET_KEY` stable and backed up; losing them makes encrypted account
data inaccessible.
