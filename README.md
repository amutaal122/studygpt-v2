# StudyGPT

A study app for students: chat with cited sources from your own notes, summaries, predicted exam questions,
flashcards and quizzes. It answers study questions only.

## Sign-in needs two Supabase dashboard settings (the code alone will not work)

Students sign in with a 6-digit code sent by email. Supabase writes that email, and **by default it sends a link,
not a code**. The app no longer accepts links, so until both steps below are done nobody can sign in.

### 1. Turn on the email provider
**Authentication > Sign In / Providers > Email**
- Enable the Email provider. Keep "Confirm email" on.
- Set **Email OTP length** to `6`.

### 2. Put the code in the email
**Authentication > Emails > Templates**, in **both** "Magic Link" and "Confirm signup":
- The body must contain `{{ .Token }}` and must **not** contain `{{ .ConfirmationURL }}`.
- Copy it from [supabase/templates/magic_link.html](supabase/templates/magic_link.html).

"Confirm signup" is what a new address receives, "Magic Link" what a returning one receives. Changing only one
leaves half your students with a link.

### Sending to real students
Supabase's built-in mailer is for testing: it allows very few messages and does not let you edit templates on
new free projects. Set up custom SMTP under **Authentication > Emails > SMTP Settings** first.

## More
- [docs/AUTH.md](docs/AUTH.md): how sign-in works, environment variables, cookies.
- [docs/DEPLOY.md](docs/DEPLOY.md): running it on a server.
