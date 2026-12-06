# Zero-Restart Sync Setup (`rmfakecloud` + `rmapi` over Tailscale)

`rmfakecloud.service` is already running on `hub-host` (`127.0.0.1:3000`), exposed
with a trusted Tailscale HTTPS certificate at:

- **URL:** `https://<hub-host>.<tailnet>.ts.net:8443`
- **Web UI:** `https://<hub-host>.<tailnet>.ts.net:8443/login`
- **CLI client:** `~/.local/bin/rmapi` (`v0.0.35`, ddvk fork)

Once paired below, `rm-hub push` and `rm-hub puzzles --push` automatically
detect `~/.rmapi` and upload through `rmfakecloud`—documents appear live on your
Paper Pro with **zero `xochitl` restart** (even if the tablet is asleep,
`xochitl` syncs them as soon as it wakes!).

## 3-Step One-Time Pairing

1. **Create a user & one-time registration code** via `podman exec rmfakecloud /rmfakecloud-docker setuser`, then log in at
   `https://<hub-host>.<tailnet>.ts.net:8443/login`.
2. **Pair `rmapi` on `hub-host`** (enter a one-time code from the Web UI):
   ```bash
   RMAPI_HOST=https://<hub-host>.<tailnet>.ts.net:8443 ~/.local/bin/rmapi
   ```
3. **Point your Paper Pro at `hub-host` via `rmfakecloud-proxy`:** Follow
   `ddvk/rmfakecloud-proxy`'s Paper Pro proxy installer (`installer-rmpro.sh`)
   pointing to `https://<hub-host>.<tailnet>.ts.net:8443`, then enter a one-time code
   in **Settings → Account** on the tablet.
   - Because Paper Pro's `tailscaled` runs with `--tun userspace-networking`,
     enable `--outbound-http-proxy-listen=127.0.0.1:1055` in
     `/home/root/.vellum/etc/default/tailscaled` and add
     `Environment=HTTPS_PROXY=http://127.0.0.1:1055` (and `HTTP_PROXY`) plus
     `After=home.mount tailscaled.service` to
     `/etc/systemd/system/rmfakecloud-proxy.service`.
   - Leave `STORAGE_URL` unset in `systemd/rmfakecloud.service` for firmware `>= 3.15`.
   - Seed an initial root hash (`generation >= 1`) via `rmapi mkdir Newspaper` before the tablet's first sync so `xochitl` doesn't reject `generation: 0`.
   - Post-OS-upgrade persistence on Paper Pro is handled by
     `/home/root/.vellum/hooks/post-os-upgrade/rmfakecloud-proxy` (using the
     saved unit `/home/root/rmfakecloud/rmfakecloud-proxy.service`), which runs
     during `vellum reenable` / reManager's **Re-apply after update**.

_(Until step 2–3 are done, `rm-hub push` continues to fall back cleanly to
Tailscale SSH.)_
