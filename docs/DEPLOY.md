# Putting StudyGPT online (one server)

One Linux server runs everything except sign-in, which uses Supabase's cloud service.

## You need
1. **A server:** Ubuntu, 8 GB RAM, 40 GB disk or more, with SSH access. Open ports 22, 80 and 443 only.
2. **A domain** whose DNS A record points at the server.
3. **A Supabase cloud project** (sign-in only; the app's data stays on your server).
4. **An email-sending service (SMTP).** Supabase's built-in email is for testing and will not reach students reliably.
   A personal Gmail works for a first test, but Google caps how many emails it sends a day and may mark them as spam:
   use a proper email service before a whole class signs up.

## A free server: Oracle Cloud and DuckDNS
Free offers change, so check the current terms when you sign up.

1. Sign up at https://www.oracle.com/cloud/free/ (a card is needed to prove who you are). Pick the home region near
   your students: it cannot be changed later.
2. **Compute > Instances > Create instance:** image *Ubuntu*, shape *Ampere (VM.Standard.A1.Flex)* with **2 OCPU and
   12 GB**, boot volume **50 GB or more**, and download the SSH key. Staying within the "Always Free" label avoids
   charges. "Out of capacity" means try again later.
3. **Networking > the instance's subnet > Security list:** add ingress rules from `0.0.0.0/0` for TCP 80 and 443.
4. At https://www.duckdns.org make a name and set its IP to the instance's public IP. Your `DOMAIN` is
   `yourname.duckdns.org`.
5. Connect with `ssh -i your-key ubuntu@SERVER_IP`, then open the server's own firewall too:
   ```bash
   sudo iptables -I INPUT -p tcp -m multiport --dports 80,443 -j ACCEPT
   sudo netfilter-persistent save
   ```

Oracle may reclaim a free server that sits idle for days, so keep the backups copied elsewhere.

## 1. Supabase
- **Authentication > Emails > Templates:** paste `supabase/templates/magic_link.html` into **both** "Magic Link" and
  "Confirm signup". Without this the email holds a link, but the app asks for a code.
- **Authentication > Providers:** keep Email on with "Confirm email" on, and turn off everything you do not use.
- **Authentication > Sign In / Providers > Email:** set the OTP length to 6.
- **Authentication > SMTP settings:** enter your email service, then raise the email rate limit to suit your class size.
- **Settings > API:** note the project URL and the *publishable* key. Never use the secret key here.

More detail: [AUTH.md](AUTH.md).

## 2. The server
Install Docker with the Compose plugin (https://docs.docker.com/engine/install/ubuntu/). The repository is private, so
add a read-only deploy key for the server in the repository's settings, then:

```bash
git clone git@github.com:amutaal122/studygpt-v2.git && cd studygpt-v2/deploy
cp .env.example .env && chmod 600 .env
nano .env
```

Fill in `.env` on the server itself; never send its contents to anyone. To make the random values:

```bash
openssl rand -hex 24                                              # POSTGRES_PASSWORD
openssl rand -hex 32                                              # STUDYGPT_JWT_SECRET
openssl rand -base64 32 | tr '+/' '-_'                            # STUDYGPT_KEY_ENCRYPTION_KEY
```

Put your own address in `STUDYGPT_STUDENT_EMAILS`, or the students-only rule locks you out. The rule is on unless
`STUDYGPT_STUDENTS_ONLY=false` is set in `.env`.

## 3. Start
```bash
docker compose up -d --build
docker compose ps          # everything "running"; migrate has exited, which is correct
docker compose logs -f backend
```
The first start downloads a 2.3 GB model; until "embedding model ready" appears, uploads and searches wait. Then check:
- `https://your-domain/api/health` says `{"status":"ok"}`
- signing in sends an email with a code, and typing it signs you in. Everyone must use the HTTPS address: the sign-in
  cookies are marked secure and never travel over plain HTTP
- an uploaded PDF becomes "ready" and a question about it is answered with a page number

## Updating
```bash
git pull && docker compose up -d --build
```
Database changes are applied before the new version starts. Changing `DOMAIN` also needs `--build`; the `SUPABASE_` values do not, but run `docker compose up -d` again so the backend picks them up.

## Backups
Every day the database and uploaded files are saved in `deploy/backups/`, newest 7 kept.
**They are on the same disk, so copy them elsewhere regularly**, for example from your PC:
`scp -r you@server:studygpt-v2/deploy/backups .` They contain student data: keep them private. Also keep a separate copy
of `STUDYGPT_KEY_ENCRYPTION_KEY`; without it, students' saved AI keys cannot be read.

Make one now: `docker compose run --rm backup once`

Restore (this **replaces** the current data):
```bash
docker compose stop backend
docker compose exec -T db pg_restore -U studygpt -d studygpt --clean --if-exists < backups/db-DATE.dump
docker compose run --rm -T --no-deps --user root --entrypoint sh backend -c "tar -xzf - -C /srv/uploads" < backups/uploads-DATE.tar.gz
docker compose start backend
```

## If something is wrong
| What you see | Likely cause |
|---|---|
| No HTTPS | DNS does not point here yet, or port 80 or 443 is closed. See `docker compose logs caddy` |
| "Invalid or expired token" after sign-in | `SUPABASE_URL` is wrong, or has a slash at the end |
| Email has a link, not a code | The template was not pasted into both places |
| Backend restarts repeatedly | Out of memory: use 8 GB, and see `docker compose logs backend` |
