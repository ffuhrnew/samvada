# Installing the core

The core is a program like any other. Desktop apps (samvada-app) start it as a sidecar, see [sidecar.md](sidecar.md);
servers run it as a service. Packages are built by the workflow `package` (Actions → package → Run workflow) and
attached to the GitHub release **latest**. They contain their own Python; nothing else has to be installed.

| System | File | Install | Remove |
|---|---|---|---|
| Debian / Ubuntu (amd64, arm64) | `samvada_<version>_<arch>.deb` | `sudo apt install ./samvada_<version>_<arch>.deb` | `sudo apt remove samvada` |
| Windows 10/11 (x64) | `samvada-core-<version>-windows-x64-setup.exe` | run it (no administrator needed) | Settings → Apps |
| macOS (Apple silicon, Intel) | `samvada-core-<version>-macos-<arch>.dmg` | open it, double-click the `.pkg` | delete `/usr/local/lib/samvada-core` and `/usr/local/bin/samvada` |

All of them put a program `samvada` on the PATH: `samvada --help`. The apps look for exactly that program.

## Is the radio working?

About 15 seconds after the start the core logs one line per Reticulum interface (`interface up:` or
`interface FAILED:` with the reason) and `N of M interfaces up`. It warns when none is up. When the core uses the
shared instance of another Reticulum program, it says so instead, because it cannot see that program's interfaces.

## Running as a service (port 8000)

For a core that runs all the time, install the package first, then run the service script that comes with it:

| System | Command | Result |
|---|---|---|
| Linux (systemd) | `sudo /usr/share/samvada/install-service.sh` | service `samvada`, user `samvada`, folder `/opt/samvada` (`data`, `reticulum`, `plugins`, `ui`, `samvada.env` with the token, root only), port 8000 |
| macOS (launchd) | `/usr/local/share/samvada/install-service.sh` (as your user, no sudo) | per-user background service, starts at login, data in `~/Library/Application Support/samvada-service`, port 8000 |

Options (both): `--listen ADDRESS` (default `127.0.0.1`; `0.0.0.0` to reach the core from the network, the token protects
it), `--port N`, `--ui-dir DIR` (a built samvada-web; on Linux `/opt/samvada/ui` is used automatically when it has an
`index.html`). Running the script again updates the service and keeps token and data. Remove it with `--uninstall`
(add `--purge` to delete token and data as well). The token is in `samvada.env`
(`sudo grep SAMVADA_TOKEN /opt/samvada/samvada.env`). The scripts are in `packaging/service/`.

Order for a desktop: 1. install the core package, 2. (optional) run the service script, 3. install samvada-app. The app
can use the service (address `http://127.0.0.1:8000` + token) or start its own core from the installed program.

Notes
- The packages are **not signed**. Windows SmartScreen asks once ("More info → Run anyway"); on macOS use right-click →
  Open, or `sudo installer -pkg samvada-core-*.pkg -target /`. Signing needs a certificate / an Apple developer account.
- Linux packages are built on Ubuntu 22.04, so they run on Debian 12+ and Ubuntu 22.04+. They do not install a service;
  for a server use the layout described in PLAN.md or write a systemd unit for `samvada`.
- With Python at hand, `pipx install git+https://github.com/ffuhrnew/samvada` gives the same program without a package.
- What is inside: the core, Reticulum, LXMF and the whole Python standard library (plugins are free-form code and may
  import any of it). The recipe is `packaging/samvada.spec`; the core's source is frozen as it is.
- Right after the start the core computes its announce stamp and keeps the CPU busy for a while; stopping it during
  that time can take up to a minute.

Troubleshooting
- **`Stamp generation IPC timeout, possible worker deadlock` in the journal** (seen on a Pi Zero 2 W): this message comes
  from Reticulum 1.6.2 (`RNS/Stamps.py`), not from samvada. After one worker has found the announce stamp, Reticulum waits
  5 s for the other worker processes to exit; on a small, busy board that can take longer, so Reticulum kills them and
  carries on. The stamp itself is already found and cached, so `announce_ready` in `GET /api/v1/status` turns `true` and the
  first announce goes out. Nothing to fix; if `announce_ready` stays `false` for many minutes, look at the CPU load and at
  the lines right before the message.
- **RNode: `Radio state mismatch` at the start** (seen with a XIAO ESP32-S3 + Wio-SX1262, firmware 1.75, on a Pi Zero 2 W):
  Reticulum 1.6.2 (`RNodeInterface`) sends its radio settings without pauses and checks the answers after 0.25 s on a
  serial line. A slow board answers later, and the interface is then marked as failed. samvada does not work around this
  (it does not change Reticulum at run time). Use an RNode that answers in time or report it to the Reticulum project.
