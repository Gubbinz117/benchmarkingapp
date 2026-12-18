# Opening the app to the internet over HTTPS

This way is free: no domain name to buy, and nothing to open on your router. It uses Tailscale,
which gives the app an address like `https://benchmarking.tail1234.ts.net` with a certificate.
People open it in a normal browser and don't need Tailscale. Tailscale can't read the traffic.
It calls this feature Funnel, says it is in beta, and limits how fast it goes.

The free plan is for personal, non-commercial use. If this becomes a work service, check with
Tailscale or use your own domain ([below](#with-your-own-domain)).

The app must be version 0.4.0 or later. `SERVER:PORT` means the address you open the app at now,
on your own network. Do the steps in order, so the app is never open before it's protected.

## 1. Get the HTTPS address, for yourself only

1. Sign up at [tailscale.com](https://tailscale.com) and choose the **Personal** plan. Turn on
   two-step sign-in for the Google, Microsoft, Apple or GitHub account you sign up with.
2. In the [admin console](https://console.tailscale.com), open **DNS**. Turn on **MagicDNS** if it
   isn't already, then under **HTTPS Certificates** select **Enable HTTPS**. The address will be
   listed publicly, so it isn't a secret.
3. Open **Settings** > **Keys** > **Generate auth key**. Keep the default options, generate it and
   copy it. It works once.
4. Portainer: **Stacks** > **Add stack**, name it `tailscale`, choose **Web editor** and paste in
   [`deploy/tailscale-stack.yml`](../deploy/tailscale-stack.yml). Add two environment variables,
   then **Deploy the stack**:
   - `TS_AUTHKEY`: the key you copied
   - `APP_ADDRESS`: `http://SERVER:PORT`
5. Admin console: **Machines** now lists `benchmarking`. In its **...** menu select **Disable key
   expiry**, or the address stops working after about six months. Select the machine to see its full
   name, which ends in `.ts.net`. That is the app's new name.

## 2. Switch the app to HTTPS only

In Portainer, open the app's stack and change its environment variables:

| Variable | Value |
| --- | --- |
| `ALLOWED_HOSTS` | add the new name and a comma before what is there already, e.g. `benchmarking.tail1234.ts.net,` |
| `HTTPS_ONLY` | `true` |
| `PROXY_COUNT` | leave out |
| `SETUP_CODE` | only for a new installation without any accounts: a long random value |

Then **Pull and redeploy**. `HTTPS_ONLY`:

- sends plain HTTP visits to HTTPS, and browsers remember that for 30 days
- keeps sign-in cookies off plain HTTP
- makes everyone set up two-step sign-in before they can do anything else
- refuses to create the first account without `SETUP_CODE`.

The old `http://SERVER:PORT` address then no longer works for signing in, also at home.
Only `/healthz` still answers there. To go back, set `HTTPS_ONLY` to `false` and redeploy.

## 3. Try it before opening it

1. Install the Tailscale app on your phone or computer and sign in with the same account. For now
   the address works only on devices signed in to your Tailscale.
2. Open `https://` followed by the new name. The first visit can take a minute, while it gets the
   certificate.
3. Sign in, set up two-step sign-in and save the recovery codes somewhere other than your phone.
4. Under **People**, check that you know every account. Turn off any that aren't needed and set
   new passwords for any that are short: the 12-character minimum only applies to new ones.

**If only you need the app away from home, stop here.** This is the safest setup, because strangers
can't reach the app at all.

## 4. Open it to everyone

1. Admin console: **Access controls**, expand the Funnel section and select **Add Funnel to policy**.
2. Portainer: open the `tailscale` stack, add the environment variable `OPEN_TO_INTERNET` with the
   value `true`, and update the stack.
3. Wait up to 10 minutes. Then turn Tailscale and Wi-Fi off on your phone and open the address.
4. Sign in with a wrong password once. In the app container's log in Portainer, `Failed sign-in`
   should show your phone's public address, not one starting with `172.` or `192.168.`. If it
   doesn't, set `OPEN_TO_INTERNET` back to `false`: one person's failed attempts could block everybody.

To close it again at any time, set `OPEN_TO_INTERNET` to `false` and update the stack.

## If someone is locked out

- Lost phone: use a recovery code, or ask an administrator to open them under **People** and
  press **Reset two-step sign-in**.
- The only administrator: in Portainer open the app's container, then **Console** > **Connect**,
  and run `python manage.py reset_two_step USERNAME`. For a forgotten password, run
  `python manage.py changepassword USERNAME`.
- "Too many failed attempts": wait 5 minutes.

## With your own domain

For a nicer address, such as `bench.example.com`, or to let only chosen email addresses as far as
the sign-in page. Only the domain costs money, often about £5 to £10 a year. Check the renewal
price, not just the first year.

1. Buy the domain from Cloudflare, or add one you have to its free plan.
2. Cloudflare dashboard: **Networking** > **Tunnels** > **Create a tunnel**, and name it. It shows an
   install command. Don't run it: copy only the long token in it, which starts with `eyJ`.
3. Portainer: add a stack from
   [`deploy/cloudflare-tunnel-stack.yml`](../deploy/cloudflare-tunnel-stack.yml), with the token as
   `TUNNEL_TOKEN`.
4. Do part 2 above with the new name, before the next step opens it to everyone.
5. Cloudflare: open the tunnel, then **Routes** > **Add route** > **Published application**. Enter the
   subdomain, choose the domain and set the service URL to `http://SERVER:PORT`.
6. Optional: add a Cloudflare Access application for the address, allowing only your people's emails.

Cloudflare can read this traffic as it passes through. With another reverse proxy, it must pass on
the original `Host` and set `X-Forwarded-Proto` and `X-Forwarded-For`. If visits pass through two
proxies, set `PROXY_COUNT` to `2`. Never forward the app's own port on your router.
