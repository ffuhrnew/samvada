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
