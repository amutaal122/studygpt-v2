# Authentication: email + one-time code

Flow: the frontend calls Supabase Auth (`signInWithOtp`, then `verifyOtp` with the code). Supabase issues a JWT; the
FastAPI backend verifies it and creates a free-plan user on first request.

## Required Supabase setting (easy to miss)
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
  The code length is `[auth.email] otp_length` (default 6); the login screen accepts 6-8 digits.
- Hosted projects send through a rate-limited built-in mailer; configure custom SMTP before real users.

## Backend env (never commit values)
- `STUDYGPT_JWT_SECRET`: HS256 secret (legacy projects).
- `STUDYGPT_JWT_JWKS_URL`: `https://<ref>.supabase.co/auth/v1/.well-known/jwks.json` for projects that sign with
  ES256/RS256 (the default for new projects and the local CLI stack).
- `STUDYGPT_JWT_ISSUER`: `https://<ref>.supabase.co/auth/v1` (recommended).
- `STUDYGPT_CORS_ORIGINS`: JSON list of allowed frontend origins, e.g. `["https://app.example.com"]`.

## Frontend env (`frontend/.env.local`, see `.env.example`)
`NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY` (publishable key only).

## Students only
`STUDYGPT_STUDENTS_ONLY=true` trusts the email address in the token, so:
- Keep **Confirm email** on in Supabase, and turn off sign-in providers you do not use. As a second line of defence the
  API accepts an address only from an emailed code or link sign-in (the token's `amr` claim), never from a password. The emailed link uses PKCE, so it works only in the browser that asked for it.
- `.edu.xx` and `.ac.xx` are trusted as a class. If a country lets anyone register one, such a domain gets in.

## Known trade-offs
- The session is kept in browser storage by supabase-js, so an XSS bug would expose it. Answers are rendered as
  Markdown with raw HTML disabled; keep it that way. Moving to cookie sessions (`@supabase/ssr`) is a later hardening.
