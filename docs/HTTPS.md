# Opening the app to the internet over HTTPS

The app serves plain HTTP. Something in front of it holds the certificate and passes visits on.
Set that up first (part 1), then switch the app to HTTPS only (part 2). Both ways need a domain
name, such as `example.com`. The examples use `bench.example.com`, and `SERVER:PORT` for the
address you open the app at now on your own network.

## 1. Put HTTPS in front

### Cloudflare Tunnel (suggested)

Nothing is opened on your router, your home address stays hidden and Cloudflare looks after the
certificate. Cloudflare can read the traffic as it passes through. The domain must be managed
by Cloudflare, whose free plan is enough.

1. Cloudflare dashboard: **Networking** > **Tunnels** > **Create a tunnel**. Name it and select
   **Create Tunnel**. It shows an install command. Don't run it: copy only the long token in it,
   which starts with `eyJ`. Treat it like a password.
2. Portainer: **Stacks** > **Add stack**, name it `tunnel`, choose **Web editor** and paste in
   [`deploy/cloudflare-tunnel-stack.yml`](../deploy/cloudflare-tunnel-stack.yml). Add the
   environment variable `TUNNEL_TOKEN` with the token, then **Deploy the stack**.
3. Cloudflare: the tunnel should become **Healthy**. Open it, then **Routes** > **Add route** >
   **Published application**. Enter the subdomain `bench`, choose your domain, and set the
   service URL to `http://SERVER:PORT`. Select **Add route**.

**Stronger still:** add a Cloudflare Access application for the same address, with a policy that
allows only your people's email addresses. Strangers then never reach the app's sign-in page.

### A reverse proxy you already run

For example Nginx Proxy Manager, Caddy or Traefik, with ports 80 and 443 forwarded to it. In
Nginx Proxy Manager:

1. **Hosts** > **Proxy Hosts** > **Add Proxy Host**. Domain name `bench.example.com`, scheme
   `http`, and the app's server address and port.
2. **SSL** tab: **Request a new SSL Certificate**, and turn on **Force SSL**.

The proxy must pass on the original `Host`, and set `X-Forwarded-Proto` and `X-Forwarded-For`.
These three do by default, or in Traefik's case when visits reach it directly.

Never forward the app's own port, or the proxy's admin port, on your router.

## 2. Switch the app to HTTPS only

In Portainer, open the app's stack and change its environment variables:

| Variable | Value |
| --- | --- |
| `ALLOWED_HOSTS` | add the new name, e.g. `bench.example.com,` before what is there already |
| `HTTPS_ONLY` | `true` |
| `PROXY_COUNT` | leave out, unless visits pass through two proxies (a tunnel to Nginx Proxy Manager is `2`) |
| `SETUP_CODE` | only for a new installation without any accounts: a long random value |

Then **Pull and redeploy**. `HTTPS_ONLY`:

- sends plain HTTP visits to HTTPS, and browsers remember that for 30 days
- keeps sign-in cookies off plain HTTP
- makes everyone set up two-step sign-in before they can do anything else
- refuses to create the first account without `SETUP_CODE`.

The old `http://SERVER:PORT` address then no longer works for signing in, also at home.
Only `/healthz` still answers there. To go back, set `HTTPS_ONLY` to `false` and redeploy.

## 3. Check it

1. Open `https://bench.example.com`. The browser should show a secure connection.
2. Sign in, set up two-step sign-in and save the recovery codes somewhere other than your phone.
3. Under **People**, check that you know every account. Turn off any that aren't needed and set
   new passwords for any that are short: the 12-character minimum only applies to new ones.
4. Sign in with a wrong password once. In the container's log in Portainer, `Failed sign-in`
   should show your own public address. If it shows the proxy's address, `PROXY_COUNT` is wrong,
   and one person's failed attempts would block everybody.

## If someone is locked out

- Lost phone: use a recovery code, or ask an administrator to open them under **People** and
  press **Reset two-step sign-in**.
- The only administrator: in Portainer open the app's container, then **Console** > **Connect**,
  and run `python manage.py reset_two_step USERNAME`. For a forgotten password, run
  `python manage.py changepassword USERNAME`.
- "Too many failed attempts": wait 5 minutes.
