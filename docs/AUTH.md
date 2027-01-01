# Authentication: emailed code or link

Flow: the page sends the address to the API (`POST /auth/otp/request`), Supabase emails a 6-digit code, and the page sends the
code back (`POST /auth/otp/verify`). The API keeps the tokens in `HttpOnly` cookies, so scripts in the page cannot read
them, and creates a free-plan user on the first request. `GET /auth/session`, `POST /auth/refresh` and
`POST /auth/logout` do the rest.

## Sign-in link
The email's link also signs in, in the browser that asked for it (PKCE: `POST /auth/link/verify`). Add the app's address
to Dashboard > Authentication > URL Configuration, both as Site URL and as a redirect URL (`https://your-app/**`).
This is the only way in with the built-in mailer on newer free projects, which cannot edit the templates.

## Required Supabase setting for codes (easy to miss)
Supabase's default "Magic Link" email contains a **link, not a code**. To email a code, the template must include
`{{ .Token }}`. Use `supabase/templates/magic_link.html`:
- Hosted: Dashboard > Authentication > Email Templates > Magic Link (and "Confirm signup" for first-time users),
  paste the template.
- Local CLI stack: in `supabase/config.toml`
  ```toml
  [auth.email.template.magic_link]
  subject = "Your StudyGPT sign-in code"
  content_path = "./supabase/templates/magic_link.html"
  ```
  The app takes exactly 6 digits: set the OTP length to 6 (hosted: Authentication > Sign In / Providers > Email).
- Hosted projects send through a rate-limited built-in mailer; configure custom SMTP before real users.

## Backend env (never commit values)
- `STUDYGPT_SUPABASE_URL` and `STUDYGPT_SUPABASE_KEY`: the project URL and *publishable* key.
- `STUDYGPT_COOKIE_SECURE`: `true` wherever the site uses HTTPS.
- `STUDYGPT_JWT_SECRET`: HS256 secret (legacy projects).
- `STUDYGPT_JWT_JWKS_URL`: `https://<ref>.supabase.co/auth/v1/.well-known/jwks.json` for projects that sign with
  ES256/RS256 (the default for new projects and the local CLI stack).
- `STUDYGPT_JWT_ISSUER`: `https://<ref>.supabase.co/auth/v1` (recommended).
- `STUDYGPT_CORS_ORIGINS`: JSON list of allowed frontend origins, e.g. `["https://app.example.com"]`.

## Frontend env (`frontend/.env.local`, see `.env.example`)
`NEXT_PUBLIC_API_URL` only. In development open the app and the API on the same host name (`localhost` for both), or
the browser will not send the cookies.

## Students only
`STUDYGPT_STUDENTS_ONLY=true` trusts the email address in the token, so:
- Keep **Confirm email** on in Supabase, and turn off sign-in providers you do not use. As a second line of defence the
  API accepts an address only from an emailed code or link sign-in (the token's `amr` claim), never from a password.
- `.edu.xx` and `.ac.xx` are trusted as a class. If a country lets anyone register one, such a domain gets in.

## Cookies
- `SameSite=Lax`, and any change made with a cookie must carry an `Origin` listed in `STUDYGPT_CORS_ORIGINS`.
- Code requests and guesses are limited per address and per IP (`app/routers/session.py`).
- An `Authorization: Bearer` token is still accepted, for tests and non-browser clients.
