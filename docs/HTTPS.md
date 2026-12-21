# Opening the app to the internet over HTTPS

This is free and everything runs in the app's own container: no domain name to buy, no second
stack and nothing to open on your router. It uses Tailscale, which gives the app an address like
`https://benchmarking.tail1234.ts.net` with a certificate. People open it in a normal browser and
don't need Tailscale. Tailscale can't read the traffic. It says public addresses (it calls them
Funnel) are in beta, and limits how fast they go.

The free plan is for personal, non-commercial use. If this becomes a work service, check with
Tailscale or use your own domain ([below](#with-your-own-domain)).

## 1. Get the address, for yourself only

1. Sign up at [tailscale.com](https://tailscale.com) and choose the **Personal** plan. Turn on
   two-step sign-in for the Google, Microsoft, Apple or GitHub account you sign up with.
2. In the [admin console](https://console.tailscale.com), open **DNS**. Turn on **MagicDNS** if it
   isn't already, then under **HTTPS Certificates** select **Enable HTTPS**. The address will be
   listed publicly, so it isn't a secret.
3. Portainer: open the app's stack, set the environment variable `TAILSCALE` to `private`, and
   **Pull and redeploy**.
4. Open the app container's **Logs** and search for `To authenticate`. Open the link below it, sign
   in to Tailscale and approve. If the link has expired, restart the container for a new one.
5. Admin console: **Machines** now lists `benchmarking`. In its **...** menu select **Disable key
   expiry**, or the address stops working after about six months. Select the machine to see its full
   name, which ends in `.ts.net`.

## 2. Try it

1. Install the Tailscale app on your phone or computer and sign in with the same account. For now
   the address works only on devices signed in to your Tailscale. The usual address at home works too.
2. Open `https://` followed by the full name. The first visit can take a minute, while it gets the
   certificate.
3. Sign in, press your name in the sidebar and set up two-step sign-in. Save the recovery codes
   somewhere other than your phone.
4. Under **People**, check that you know every account. Turn off any that aren't needed and set
   new passwords for any that are short: the 12-character minimum only applies to new ones.

**If only you need the app away from home, stop here.** This is the safest setup, because strangers
can't reach the app at all.

## 3. Open it to everyone

1. Portainer: change `TAILSCALE` to `public` and redeploy the stack. This also turns on `HTTPS_ONLY`:
   - everyone must set up two-step sign-in before they can do anything else
   - the usual address at home stops working for signing in. Use the new one there too.
   - an app without any accounts refuses to create the first one, unless you set `SETUP_CODE` to a
     long random value and enter it.
2. Open the app container's **Logs** and search for `Funnel`. If there's a link to turn it on, open it
   and approve. With no link and no `Tailscale is ready (public)`, allow it by hand: admin console,
   **Access controls**, **JSON editor**, and add this after the first `{`, unless there is already a
   `nodeAttrs` section. Save, then restart the container.
   `"nodeAttrs": [{"target": ["autogroup:member"], "attr": ["funnel"]}],`
3. Wait up to 10 minutes. Then turn Tailscale and Wi-Fi off on your phone and open the address.
4. Sign in with a wrong password once. In the container's log, `Failed sign-in` should show your
   phone's public address, not `127.0.0.1`. If it doesn't, go back to `private`: one person's failed
   attempts could block everybody.

To close it again at any time, set `TAILSCALE` to `private` or `off` and redeploy.

## If someone is locked out

- Remembered devices: after a code, people can choose to need only their password in that browser for 30 days. Changing
  the password, or resetting two-step sign-in, makes every device need a code again.
- Lost phone: use a recovery code, or ask an administrator to open them under **People** and
  press **Reset two-step sign-in**.
- The only administrator: in Portainer open the app's container, then **Console** > **Connect**,
  and run `python manage.py reset_two_step USERNAME`. For a forgotten password, run
  `python manage.py changepassword USERNAME`.
- "Too many failed attempts": wait 5 minutes.

## With your own domain

For a nicer address, such as `bench.example.com`, or to let only chosen email addresses as far as
the sign-in page. This one needs a small second stack. Only the domain costs money, often about £5 to £10 a year. Check the renewal
price, not just the first year.

1. Buy the domain from Cloudflare, or add one you have to its free plan.
2. Cloudflare dashboard: **Networking** > **Tunnels** > **Create a tunnel**, and name it. It shows an
   install command. Don't run it: copy only the long token in it, which starts with `eyJ`.
3. Portainer: add a stack from
   [`deploy/cloudflare-tunnel-stack.yml`](../deploy/cloudflare-tunnel-stack.yml), with the token as
   `TUNNEL_TOKEN`.
4. Portainer: in the app's stack, set `HTTPS_ONLY` to `true`, set `TAILSCALE` to `off` and add the new
   name and a comma at the start of `ALLOWED_HOSTS`. Do this before the next step opens it to everyone.
5. Cloudflare: open the tunnel, then **Routes** > **Add route** > **Published application**. Enter the
   subdomain, choose the domain and set the service URL to `http://SERVER:PORT`.
6. Optional: add a Cloudflare Access application for the address, allowing only your people's emails.

Cloudflare can read this traffic as it passes through. With another reverse proxy, it must pass on
the original `Host` and set `X-Forwarded-Proto` and `X-Forwarded-For`. If visits pass through two
proxies, set `PROXY_COUNT` to `2`. Never forward the app's own port on your router.
