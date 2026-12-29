# 0023: The installer puts the Pi on the tailnet, and a firewall keeps the hub to the tailnet and the home network

- Status: Accepted; Hakim confirmed Tailscale in stage 2 in #6 on 29 Dec 2026. To check on a real Pi and an iPhone.
- Date: 27 Dec 2026
- Ticket: #29. Spec: FR-47, NFR-08, NFR-20, Q-10

## Decision

- **The same command** as stage 1, `sudo ./deploy/pi/install.sh`, now does stage 2's Tailscale step too. `--no-tailscale` leaves it out, and puts the hub back on the Pi only if an earlier run opened it.
- **Tailscale's own package.** The installer adds Tailscale's apt repository and key from `pkgs.tailscale.com`, the way Tailscale's install script does, for Raspberry Pi OS and Debian, and installs `tailscale`. It sets `tailscaled` to start on boot. If Tailscale is installed already, it is used as it is.
- **The auth key lives in the secrets file**, in a new `[tailscale]` table with one optional key, `auth_key` (decision 0007's file, `/var/lib/finjan/.config/finjan/secrets.toml`, mode 600). If the Pi isn't on the tailnet and the file has no key, the installer asks for one on the Pi, with `finjan-secrets-setup --ask-tailscale-key`. The key isn't shown, Enter skips it, and something that doesn't start with `tskey-` is refused. For a file that is there, the table is added to its end and nothing else changes; if the file then doesn't load, it is cut back to what it was.
- **The key never goes on a command line.** A new command, `finjan-tailscale-key`, runs as the hub's user, reads the key with the hub's own loader and prints it only into a pipe, never to a terminal. The installer pipes it into `tailscale up --auth-key=file:/dev/stdin`. The key is in no argument, no log and no output. It is a secret like the others, so it prints as `[redacted]` in the hub's logs too.
- **`tailscale up` runs once.** The installer runs it only when the Pi isn't on the tailnet (`BackendState` isn't `Running`), with `--hostname=finjan`, `--accept-dns=false` and `--reset`. Later runs see the Pi on the tailnet and leave it as it is, so the key is used once. A Pi that was logged in and turned off comes back up with no key.
- **The hub's address.** Once the Pi is on the tailnet, a drop-in, `/etc/systemd/system/finjan-hub.service.d/tailnet.conf`, sets `FINJAN_HOST=0.0.0.0`, and the hub listens on every address. Without Tailscale, or with `--no-tailscale`, it stays on `127.0.0.1`. `FINJAN_HOST` in `/etc/finjan/hub.env` still wins over the drop-in.
- **A firewall decides who reaches it.** `finjan-firewall.service` loads `/etc/finjan/firewall.nft` (nftables) before the network comes up. Its own table, `inet finjan`, lets three kinds of traffic reach the hub's port and drops the rest: this Pi itself (`lo`, for the touchscreen), the tailnet (`tailscale0`) and the home network (private and link-local addresses: `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.0.0/16`, `fc00::/7`, `fe80::/10`). Nothing else on the Pi is touched: no `flush ruleset`, and Tailscale's own rules stay as they are. The port comes from `FINJAN_PORT` in `hub.env`, or 8000. The hub's drop-in `Requires=` the firewall, so if the firewall can't load, the hub doesn't start open.
- **If the Pi can't join** (no key, a spent or expired key, no network), the installer says so and finishes, and the hub stays on the Pi only, as in stage 1. A hub that an earlier run opened stays open, because the firewall still guards it.
- **Tests without a Pi or a Tailscale account:** pytest on the secrets table, both commands, the units and the firewall's rules; shellcheck on the scripts; and the container dry run, now with a mock `tailscale` (`tests/installer/mock-tailscale`) that never reaches Tailscale. The dry run follows a fake key from the prompt into the secrets file and into `tailscale up`, checks it was read from the pipe and was never on a command line or in the output, checks a second run doesn't use it again, and checks `--no-tailscale`, a spent key and a bad secrets file. It loads the firewall for real, in the container's own network namespace (`--cap-add NET_ADMIN`).

## Why

- NFR-08 says the web app and desktop clients reach the Pi only through Tailscale. #29 asks for the local network as well, so the touchscreen and a phone at home still work when the internet is down (#22).
- A firewall in front of a hub that listens on every address is simpler and sturdier than binding to the tailnet address: that address only exists once `tailscaled` is up, so a hub bound to it would fail at boot when the Pi is offline. Matching `tailscale0` by name works before the interface exists.
- Keeping the key in the secrets file keeps it with the other secrets, readable by the hub's user alone, and out of the repo, the shell history and any chat (NFR-10). Asking for it in the installer keeps setup to one command.
- `--accept-dns=false` keeps the Pi's own DNS, so recipe sync never depends on the tailnet's DNS settings. The Pi doesn't need to look up other tailnet names.
- **Free plan (NFR-20):** the Personal plan is free and allows six users and sharing a device with others. Finjan uses nothing past it: no tags, no access rule changes, no Funnel, Serve or subnet routes. Two people's phones and computers plus the Pi fit easily.

## What follows

- **For Hakim, on the real Pi and the iPhones** (docs/setup.md): make a one-off auth key in the Tailscale admin console, run the installer and paste it, then turn off key expiry for the Pi so it doesn't drop off the tailnet after the default 180 days. Set up Tailscale on each iPhone, and check the test in #29: on mobile data with Tailscale on the web app opens, with it off it doesn't.
- The brother reaches the Pi by being invited to Hakim's tailnet, or by Hakim sharing only the Pi with his own Tailscale account. Either fits the free plan; sharing shows him only the Pi.
- The address is plain `http://finjan.<tailnet>.ts.net:8000/`. If the iPhone web app (#30) needs HTTPS to install to the Home Screen, `tailscale serve` with Tailscale's free HTTPS certificates is the next step; that ticket decides.
- Home-network access is by source address. A home router that forwards port 8000 from the internet would still be stopped, because those sources aren't private. A phone that reaches the Pi over IPv6 with a public address at home is stopped too, and falls back to IPv4.
- The warning before Tailscale's free plan runs out is #83.
- After changing `FINJAN_PORT`, run the installer again so the firewall follows it.
