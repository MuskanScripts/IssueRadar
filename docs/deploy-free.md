# Deploying FirstPR for free

The whole platform (web, API, worker, Postgres, Redis and HTTPS) runs on one free server with
`infra/compose/compose.prod.yaml`. This guide uses an Oracle Cloud Always Free VM and a free
DuckDNS name; `scripts/deploy-free.sh` does everything on the server. The paid options are in
[deploy.md](deploy.md).

Render's free plan does not fit: it has no free background worker, and free databases are
deleted after 30 days.

## 1. The server (Oracle Cloud, about 15 minutes)

1. Sign up at <https://cloud.oracle.com/free>. A card is asked for to check who you are;
   Always Free resources are not charged.
2. **Compute → Instances → Create instance.**
   - Image: **Canonical Ubuntu 24.04**.
   - Shape: **Ampere → VM.Standard.A1.Flex**, **2 OCPU, 12 GB**. Stay inside the Always Free
     allowance: going over gets the VM disabled.
   - Add your SSH public key (or let Oracle make one and download it).
   - "Out of capacity": try another availability domain, or again later.
3. **Open ports 80 and 443:** on the instance page, open the subnet → its security list →
   **Add ingress rules**: source `0.0.0.0/0`, TCP, destination ports `80,443`. Add one more
   for UDP `443` (HTTP/3). The script opens them on the server itself.
4. Note the VM's **public IP address**.

### Or: AWS (free for up to 6 months)

New AWS accounts get up to $200 of credits for 6 months instead of a forever-free server.
**EC2 → Launch instance:** Ubuntu 24.04, **t3.small** (x86, 2 GB; about $15 a month, so the
credits last the full 6 months), a 30 GB gp3 disk, and a security group allowing SSH from your
IP plus HTTP and HTTPS from anywhere. Under **Advanced details → Credit specification**, choose
**Standard**: the default, Unlimited, bills extra whenever the CPU runs hot for long (the first
build, a big sync), while Standard only slows down. Then **Elastic IPs → Allocate** and associate it with the
instance, so the address survives restarts. The script adds swap on small servers.
Set a **budget alert** (Billing → Budgets) at $1 so you hear before anything is charged, and
move to another server or a paid plan before the credits or the 6 months run out.

## 2. A free domain (DuckDNS, 2 minutes)

Sign in at <https://www.duckdns.org>, add a subdomain (for example `firstpr`) and set its IP
to the VM's public IP. Your address is then `firstpr.duckdns.org`. A domain you own works the
same way: point its A record at the IP.

## 3. The GitHub App (10 minutes)

Make a production app at <https://github.com/settings/apps/new> with the values in
[deploy.md, section 1](deploy.md#1-the-production-github-app), using your domain. The script
prints the four URLs and makes a webhook secret for you to paste in, so you can also fill the
app in while it waits. Then generate a client secret and a private key (a `.pem` file), and
install the app on your own account.

## 4. Run the script

Copy the private key to the server and connect:

```sh
scp -i your-ssh-key path/to/app.private-key.pem ubuntu@<ip>:~/app.pem
ssh -i your-ssh-key ubuntu@<ip>
```

On the server:

```sh
curl -fsSL https://raw.githubusercontent.com/MuskanScripts/IssueRadar/main/scripts/deploy-free.sh -o deploy-free.sh
bash deploy-free.sh
```

It asks for the domain, the app's ID, URL name, client ID, client secret, the key's path
(`/home/ubuntu/app.pem`), your GitHub login and whether to start invite-only. Everything else
(database password, token key, webhook secret, metrics token) is generated. The first build
takes 10 to 20 minutes; then open `https://<your-domain>`.

Delete `~/app.pem` afterwards; the key now lives in `infra/compose/.env`.

## Updating

Push to `main`, then on the server run `bash deploy-free.sh` again. It pulls the code,
rebuilds and restarts, keeping your settings and data.

## Backups

The script schedules `scripts/backup.sh` every day at 03:30 into `~/IssueRadar/backups`
(14 days kept). Copy that folder and `infra/compose/.env` off the server now and then: without
the `.env` file the stored GitHub tokens cannot be decrypted.

## When something is wrong

```sh
cd ~/IssueRadar
docker compose -f infra/compose/compose.prod.yaml --env-file infra/compose/.env ps
docker compose -f infra/compose/compose.prod.yaml --env-file infra/compose/.env logs -f proxy api worker
```

- **The site does not load:** check the security list has 80 and 443, and that the domain's
  IP is the VM's.
- **Certificate errors:** the proxy logs say why; usually the domain does not point at the VM
  yet. Caddy retries by itself.
- **Sign-in fails:** the app's Callback URL must be exactly
  `https://<your-domain>/api/v1/auth/github/callback`.
