# Fleet host — Stage 0

Get the Claude Code agent fleet off your laptop and onto one fat Linux VM this
week, with almost no rebuild. Your `/goal` behavior, routines, dispatcher, and
worktrees run **unchanged** — just on a box that won't swap itself to death at
ten concurrent sessions. You drive it from your Mac over SSH; sessions live in
tmux so you can detach and reattach from laptop or phone.

This directory is a self-contained, **repo-agnostic** provisioning kit. It has
nothing to do with the research code in the rest of this repository — it just
happens to live here. It manages *many* repos across *any* git host (GitHub and
Bitbucket side by side).

> **Stage 0 vs Stage 1.** This is the cheap bridge: a plain VM, your setup
> lifted onto it, cost = the VM. It kills the acute pain now. Stage 1 (cloud
> Managed Agents — environments, vaults, sessions, webhooks, scheduled
> deployments) is the real cloud-native move. Every piece here is built to map
> cleanly onto that later; see [Stage 0 → Stage 1](#stage-0--stage-1) at the end.

---

## The picture

```
   your Mac / phone                       one fat Linux VM (64–128 GB RAM)
   ┌───────────────┐        SSH           ┌──────────────────────────────────┐
   │  claude CLI   │◀────────────────────▶│  tmux ── claude session (MOR-123) │
   │  attach/detach│   reattach anytime   │  tmux ── claude session (MOR-124) │
   └───────────────┘                      │  Docker (native) ── containers    │
                                          │  uv · node · git (GitHub + BB)    │
                                          │  your dispatcher + routines        │
                                          └──────────────────────────────────┘
```

On **Linux, OrbStack disappears.** OrbStack is the Mac shim that gives Macs fast
containers; on Linux you get them natively through Docker, so that whole layer is
gone. `bootstrap.sh` installs Docker CE directly. You lose the desktop GUI
polish; you gain all the RAM.

---

## Prerequisites

- A Linux VM, **Ubuntu 22.04/24.04 or Debian 12** (any provider — Hetzner, EC2,
  GCP, a bare box). **64–128 GB RAM** is the point; 8+ vCPUs and 100+ GB disk.
- SSH access as a sudo-capable user (not necessarily root).
- Your Claude Code login, and access tokens or SSH keys for your git hosts.

## Quickstart

```bash
# on the VM, as the user that will run the fleet:
git clone <this-repo> ~/residual && cd ~/residual/fleet

cp config/fleet.env.example  config/fleet.env     # tune swap, workspace path, etc.
cp config/repos.example.tsv  config/repos.tsv     # list the repos your fleet works on

./bootstrap.sh                 # Docker + Claude Code + uv + tmux + system tuning
#   ↳ re-login (or `newgrp docker`) afterward so the docker group applies

claude                         # then /login to authenticate Claude Code
./bin/fleet-credentials setup  # git auth for GitHub + Bitbucket (see below)
./bin/fleet-clone              # clone/replicate every repo in repos.tsv
./bin/fleet-doctor             # verify: RAM, Docker, tuning, credentials
```

Then start a reattachable session:

```bash
./bin/fleet-session <repo> [branch]     # opens claude in tmux; reattach from anywhere
```

`make` on its own lists the same steps as targets (`make bootstrap`, `make
doctor`, …).

---

## What each piece does

| Command / file | Job |
|---|---|
| `bootstrap.sh` | Idempotent host provisioning: Docker CE (native), Node + Claude Code, `uv`, tmux/git/jq/ripgrep, then tuning — swap, `vm.swappiness`, inotify watches, open-file limits. Re-runnable. |
| `config/fleet.env` | Host config: workspace path, swap size, sysctl targets, Node version. Copied from `.example`. |
| `config/repos.tsv` | Your repo manifest — one line per repo, any host, with an optional per-repo setup command. Copied from `.example`. |
| `bin/fleet-credentials` | Multi-host git auth (GitHub + Bitbucket): trusts SSH host keys and/or wires per-host HTTPS token helpers. |
| `bin/fleet-clone` | Clones/updates every repo in the manifest into `$WORKSPACE_DIR`. Fresh clones run their setup; existing repos only fetch (never force-reset — in-flight worktrees are safe). One repo failing doesn't abort the sweep. |
| `bin/fleet-worktree` | Thin multi-repo `git worktree` helper — `add`/`list`/`rm`/`path` for any repo, per-ticket. |
| `bin/fleet-session` | Opens a Claude Code session in a detached tmux window (the reattachable equivalent of `claude --bg`). On a branch it spins up a worktree first. |
| `bin/fleet-doctor` | Preflight: hardware headroom, tooling, kernel tuning, and per-host credentials. Non-zero exit on hard failures. |
| `Dockerfile.workspace` | Optional generic native-Docker image for running a session in a container instead of on the host — the seed of a Stage-1 environment image. |

---

## Multi-host git auth (GitHub + Bitbucket)

Your repos live on more than one host. Both are first-class. Pick per host — or
mix — between two mechanisms; the URL scheme in `repos.tsv` selects which:

**SSH (recommended).** Add an SSH key to each host (GitHub → Settings → SSH keys;
Bitbucket → Personal settings → SSH keys). Put the private key in `~/.ssh` on the
box. Use `git@github.com:owner/repo.git` / `git@bitbucket.org:workspace/repo.git`
URLs. `fleet-credentials setup` adds both hosts to `known_hosts`. No tokens on
disk; push/pull just work.

**HTTPS + token.** For `https://…` URLs, `fleet-credentials setup` installs a git
credential helper per host that reads a token from a mode-`0600` file:

- GitHub → a **Personal Access Token** in `~/.config/fleet/github.com.token`
- Bitbucket → a **repository/workspace Access Token** in `~/.config/fleet/bitbucket.org.token`

The helper hands git `username=x-access-token` (GitHub) / `x-token-auth`
(Bitbucket) plus the token. Check what's configured with `fleet-credentials
status`.

> **The credential principle** (which becomes literal in Stage 1's vaults):
> tokens live only in `~/.config/fleet/*.token` at `0600`, read on demand by the
> git helper. They are **never** printed, never baked into env vars, mounted
> files, or a system prompt, and never handled by the agent itself — git wires
> them into the remote for you, so push/pull work from inside every session
> without the model ever seeing a credential. `.gitignore` here keeps them out of
> the repo. Don't shortcut a token into anything the agent can read.

---

## Driving it from your Mac (and phone)

The box is headless; you attach to it.

```bash
# open/continue a session on the box, from your Mac:
ssh <fleet-host>
cd ~/residual/fleet && ./bin/fleet-session residual MOR-123

# or attach straight to a running session's tmux in one shot:
ssh <fleet-host> -t tmux attach -t fleet-residual-MOR-123
```

Because every session runs inside tmux, an SSH drop doesn't kill it — the agent
keeps working; you reattach later from a different machine. `Ctrl-b d` detaches
without stopping it. Your existing `claude agents` remote-control workflow layers
on top of this for attaching from the phone; tmux is the always-works floor.

Sessions persist across disconnects, which is exactly what you want for
hours-long runs — and exactly why you must **not let them idle** (see below).

---

## Porting your laptop setup ("almost no rebuild")

The whole point of Stage 0 is that your existing pieces move over as-is:

- **`/goal`, routines, custom commands, skills** — copy your Claude Code config:
  `rsync -a ~/.claude/ <fleet-host>:~/.claude/` (and `~/.claude.json` settings).
  They run unchanged.
- **Dispatcher** — copy it onto the box and point it at `$WORKSPACE_DIR`. It
  keeps spawning sessions exactly as before; on Linux it can spawn *many* more
  before memory pressure. It can call `fleet-session`/`fleet-worktree`, or keep
  using its own `claude --bg` spawn — both work.
- **Worktrees** — `fleet-worktree` is a thin wrapper over plain `git worktree`;
  if your flow already shells out to `git worktree`, nothing changes. Worktrees
  land under `$WORKSPACE_DIR/.worktrees/<repo>/<branch>`.

Nothing here rewrites your orchestration. It provisions the box, replicates your
repos across both git hosts, and gives you reattachable sessions.

---

## Keeping it healthy

- **RAM is the win, swap is the seatbelt.** `bootstrap.sh` adds a modest swap
  file and sets `vm.swappiness=10`, so swap is touched only under genuine
  pressure instead of thrashing at ten sessions like the laptop did. `fleet-doctor`
  flags a box that's under-provisioned or mis-tuned.
- **Don't let sessions idle.** A long-lived session bills at standard token rates
  **plus ~$0.08/session-hour**, and that multiplies across many long-running
  sessions. Kill finished ones (`fleet-session --kill <repo> [branch]`); don't
  leave a dozen idle tmux sessions parked overnight.
- **inotify + open files.** Watchers and dev servers across many sessions exhaust
  the stock 8192 inotify watches and 1024-ish file limit instantly; bootstrap
  raises both. Re-login after bootstrap so the `nofile` limit applies.

## Security: limited networking

Once one ticket runs end-to-end, **flip to limited, allowlisted egress.** For an
agent running unattended, that is the single most impactful security change you
can make. On a plain VM the Stage-0 approximation is a host firewall that permits
only what the fleet needs — your git hosts, the Anthropic API, your package
mirrors — and denies the rest:

```bash
# sketch — adapt the allowlist, then default-deny egress (ufw/nftables)
sudo ufw default deny outgoing
sudo ufw allow out 22/tcp                     # ssh
sudo ufw allow out 443/tcp                    # https: git hosts, API, registries
sudo ufw allow out 53                         # dns
sudo ufw enable
```

Port-443-wide is coarse; tighten to specific destinations as you learn the
fleet's real traffic. In Stage 1 this becomes a declarative per-environment
network policy.

---

## Stage 0 → Stage 1

Each piece here has a deliberate counterpart in cloud Managed Agents, so nothing
is throwaway:

| Stage 0 (this kit) | Stage 1 (Managed Agents) |
|---|---|
| `Dockerfile.workspace` + per-repo setup commands | **Environment** — the sandbox image (packages, services, mounts). The one hard part; this is its seed. |
| `~/.config/fleet/*.token` + git credential helpers | **Vaults** — credentials keyed by server URL; git token wired into the remote, never seen by the agent. |
| Your `/goal`/routines/skills copied to `~/.claude` | **Agent** — model + system prompt/skill + toolset + `mcp_servers`, defined once. |
| `fleet-session` (tmux) per ticket | **Session** per ticket — `sessions.create(agent, environment, vaults)`, persists through disconnects. |
| SSH/tmux "ping me" (manual) | **Webhooks** — subscribe to `session.status_idle`, fan to Slack. |
| Your dispatcher copied onto the box | **Scheduled deployment** — cron-fired, queries Linear for Todo tickets, opens a session per ticket. No scheduler to host. |

The order of attack for Stage 1: get **one** ticket running end-to-end in a
hand-built cloud session first (agent + environment + vaults + a single
`sessions.create`) — that flushes out the environment image, which is the hard
80%. Once one ticket goes green, the dispatcher loop and webhook notifier are
fast to wrap around it.

Docs that map to these steps: the Managed Agents quickstart, environments
(custom images), vaults, the MCP connector page, webhooks, and scheduled
deployments.
