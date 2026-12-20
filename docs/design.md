# Omni Bootstrap

**Design proposal · 20 December 2026**

Omni Bootstrap prepares one Ubuntu machine for the Omni applications and pools
the operator selects. A successful installation leaves each new systemd service
**installed, stopped and disabled**. The operator decides when to start it.
An existing instance can keep serving users throughout preparation.

The first release targets Ubuntu 24.04 LTS on x86-64. Start from a normal
administrator account with sudo access. Each project uses one checkout for
development and service execution. Service profiles can specify hardware
requirements. Hostnames, GPU assignments and SSH routes stay machine-specific.

## What the operator does

1. Obtain a reviewed copy of this repository. On a fresh machine, use a
   verified archive or install Git from Ubuntu and clone the repository.
   Arrange read access to any private projects under the operator's account.
2. Select services interactively or supply a local machine file. Review the
   accounts, directories, repositories, packages, units and conflicts in the plan.
3. Approve the proposed changes. The installer asks for sudo only for system
   operations. It records work it could complete and explains what remains.
4. Verify the installation. Resolve missing prerequisites and rerun the same
   selection. Start services separately when the machine is ready.

The proposed interface is shown below. The commands are not implemented yet.

```sh
./setup.py plan    --machine ~/omni-machine.json
./setup.py install --machine ~/omni-machine.json
./setup.py verify  --machine ~/omni-machine.json
```

| Command | Contract |
| --- | --- |
| `plan` | Print proposed changes. No sudo, downloads, writes or service probes. Mark facts that require more access as unknown. |
| `install` | Recheck the plan, show any differences before applying them, prepare selected services and run offline verification. |
| `verify` | Check files, permissions, dependencies and units without running application startup code. Leave services and configuration unchanged. |

With no machine file, offer the same choices in a terminal. In unattended use,
require explicit selections. An empty selection makes no changes.

## What belongs where

Use Python 3 and the standard library to plan an install before any application
environment exists. Keep one profile per service in Omni Bootstrap. A machine
file selects profiles and overrides their defaults.

| Source | Owns |
| --- | --- |
| Omni Bootstrap | Service profiles, account policy, supported package sources, directory layout, systemd templates, installation order and checks. |
| Each project | Its source, Python dependencies, supported runtime options, configuration schema and service-specific verification tools. |
| Local machine file | Selected services, checkout and model roots, requested features, GPU assignments, ports, paths and external endpoints. |
| Operator | Git authentication, secret values, model access, package approvals and activation. |

Profiles identify a repository, revision policy, runtime account, Python
requirements, system packages, writable paths, unit and verification rules.
Reuse project manifests such as `pyproject.toml`. Keep machine overrides out
of Git. A profile can reference a secret by name or location. Neither profiles
nor machine files contain credentials, shell fragments or arbitrary sudo commands.

For example, this machine hosts chat and speech synthesis. Its language model
runs on a different machine.

```json
{
  "projects_root": "/srv/projects",
  "models_root": "/srv/models",
  "services": ["omni-chat", "tts-pool"],
  "endpoints": {
    "llm-pool": "https://llm.example.org"
  }
}
```

Resolve each required dependency to a selected local service or an explicit
existing endpoint. Show missing dependencies before installation. An optional
feature can remain off. If the operator requests it, report its missing
requirements explicitly. Selecting a client never silently installs a GPU
backend or opens a network listener.

## Accounts and files

| Account | Responsibility |
| --- | --- |
| Invoking administrator | Owns the project checkouts and virtual environments. Performs Git operations using their own credentials. |
| `omni-chat`, `omni-translate`, `omniscripta` | Each application runs under its own system account. |
| `ai-pools` | LLM, ASR, TTS, Image and Video Pool share GPU and model access. Each keeps its own unit, environment and state directory. |
| `sandbox-pool` | Runs the Sandbox Pool launcher under its existing isolation contract. |

Service accounts have no interactive login or sudo rights. Grant each service
read and execute access to its code and environment, with write access only to
its declared state, cache and runtime paths. Keep the administrator's home,
SSH agent, Git credentials and unrelated service data out of reach.

The shared pool account is one trust boundary. Separate directories alone
cannot prevent one pool from reading another pool's files under the same UID.
Likewise, anyone who can edit a live checkout can affect the service that
executes it. Keep privileged installer inputs outside those checkouts.

| Proposed default | Ownership and use |
| --- | --- |
| `/srv/projects/<repo>` | Administrator-owned checkout and `.venv`. The service can read the working tree. Git metadata stays private to the administrator. |
| `/srv/models` | Existing model store or a new empty directory. Grant read access to selected runtimes. Put writable caches elsewhere. |
| `/etc/<service>` | Root-managed service configuration and restricted secret references. |
| `/var/lib/<service>` | Persistent service data, including databases and uploads. |
| `/var/cache/<service>`, `/run/<service>` | Disposable cache and runtime state. Systemd can create runtime directories at start. |

Several pools read ignored `config/local.json` overrides. Preserve existing
overrides and never put secret values in tracked defaults. If a project still
depends on a developer's home path, report the exact setting that needs work.

## Installation sequence

1. **Inspect the host.** Record the Ubuntu release, CPU architecture, available
   RAM and disk space, Python interpreters, GPUs, drivers and runtime versions.
   Inspect users, groups, paths, system and user units, sockets and listening
   ports. Flag unknown ownership and unsupported combinations.
2. **Prepare the host.** Show the package transaction and account changes.
   Install required Ubuntu packages for the selected profiles. Flag removals,
   driver changes, reboots or potential service restarts for separate maintenance.
   Skip package changes that could disrupt a live host. Create missing accounts
   and directories.
3. **Fetch code.** Clone as the administrator. Resolve the requested revision
   and record the full commit ID. A new clone can follow the project's default
   branch on first install. Reruns keep the recorded revision. Check the origin,
   revision and local changes before reusing a checkout.
4. **Build environments.** Create a separate virtual environment per project
   where applicable. Install dependencies without sudo. Use project locks and
   pinned assets where available. Record interpreter and package versions and
   flag unpinned dependencies.
5. **Configure services.** Resolve endpoints, paths, ports, data locations and
   enabled features. Generate missing configuration from supported defaults.
   Validate existing configuration without overwriting it. Bind new network
   services to loopback by default. Leave firewall and public access unchanged.
6. **Install units.** Render reviewed system service definitions with explicit
   users, groups, working directories and absolute executable paths. Check the
   unit and its dependencies before placing it in the system unit directory.
   Leave all new units disabled and stopped, including any activation sockets
   or timers. Preserve existing system and user units.
7. **Verify and report.** Check access as the intended service user, validate
   dependencies, and check systemd definitions with `systemd-analyze verify`.
   Confirm that protected data stays inaccessible and existing services kept
   their previous activation state.

### Reruns and interrupted work

Keep an installation record per managed service with its source revision,
profile version, paths and checksums of generated, non-secret files. On each
run, compare the record with the actual machine. Never trust a previous success
alone. A matching installation needs no changes. Preserve a service that
the operator has since enabled or started. Removing a selection never uninstalls
a service.

Write new files atomically where possible. Recheck completed steps on a rerun.
Resume at the first incomplete step. An interrupted clone, a changed unit or a
directory owned by someone else needs an explicit resolution. Never reset a
checkout, replace a database, recursively change ownership of existing data or
adopt an unmanaged installation by guessing.

A failed prerequisite blocks the affected service and its dependents.
Independent work can continue. If a shared safety check fails, stop the
affected system changes. Never relax a permission, skip a hash check or run
an isolated workload directly on the host to finish installation.

### Privileged work

The operator reviews the bootstrap revision before use. Limit privileged
operations to validated package, account, directory and unit changes. Validate
paths, ownership, symlinks and allowed values again at the privilege boundary.
Use a trusted interpreter and system commands. Never run a cloned project's
installer, dependency build or agent-generated command as root.

Coding agents can explain a report, diagnose a problem and propose changes.
Require the operator to approve changes to the plan. A process that
can edit the privileged installer can change what runs as root. Keep the
reviewed copy and its privileged inputs protected from such edits.

## First project inventory

This inventory records installation work still to do. Mark a profile as
supported only after testing it on a clean machine.

| Project | First profile requirements and exceptions |
| --- | --- |
| [OmniChat](https://github.com/Bobcat/omni-chat) | Set the LLM endpoint and an explicit `OMNICHAT_CHAT_DB` path. Its default follows the service user's home. Check the pinned realtime ASR dependency. Configure speech, search and sandbox features separately. |
| [Omni Translate](https://github.com/Bobcat/omni-translate-app) | Resolve its ASR and translation clients, live engines and selected pool endpoints. Keep local overrides and provider credentials private. |
| [OmniScripta](https://github.com/Bobcat/omniscripta) | Check the API, frontend, transcription queue and worker paths separately. The existing production unit expects a specific checkout layout and user. |
| [LLM Pool](https://github.com/Bobcat/llm-pool), [TTS Pool](https://github.com/Bobcat/tts-pool), [Image Pool](https://github.com/Bobcat/image-pool) | Existing units or launch scripts reference a developer's home. Resolve backend-specific environments, model paths, GPU access and caches per pool. |
| [Video Pool](https://github.com/Bobcat/video-pool) | Verify the selected backend, models, local overrides and service entry point. |
| [ASR Pool](https://github.com/Bobcat/asr-pool) | Resolve the model runtime and API address. Select the current pool service explicitly among the available unit examples. |
| [ASR Worker](https://github.com/Bobcat/asr-worker) | Watches an application queue on disk and submits jobs to ASR Pool. Decide which application owns the queue and grant only the needed access. |
| [Translation Services](https://github.com/Bobcat/translation-services) | Install the local `packages/omnidoc` dependency before the application. Resolve the selected translation and rendering backends. |
| [LLM Workbench](https://github.com/Bobcat/llm-workbench) | Check the `llm-workbench` entry point and configured service endpoints. Treat tunnels as deployment choices. |
| [Sandbox Pool](https://github.com/Bobcat/sandbox-pool) | Use the dedicated procedure below. |

Confirm the account assignments for ASR Worker, Translation Services and
LLM Workbench before enabling their profiles. Keep coding-agent accounts,
OmniWatch, public routing, SSH tunnels and migration outside the first installer.

### Sandbox Pool

Follow the [Sandbox Pool installation contract](https://github.com/Bobcat/sandbox-pool/blob/f45cae91fcdb1d3261eeae9ceffa015f2070535f/docs/local-pool.md).
The launcher requires a separate account, no supplementary groups, and
65,536 subordinate UIDs and GIDs. Verify allocations before use. The
authorized client UID must differ from root and the pool UID. The current
client is OmniChat.

Keep the root-owned launcher, pinned runtime and images under the project's
expected paths. The clone does not include all runtime assets. Block installation
on missing assets or hash mismatches. Verify the unit's isolation settings
offline. Verify the actual volatile mounts, cgroup delegation, client access
and cleanup in a separate live test on an isolated installation.

An existing pool may already authorize the old OmniChat UID. Leave that
authorization unchanged during preparation. Record the required UID change
for the later cutover.

## How to read the result

Report installation, readiness and live operation separately.

| Question | Evidence |
| --- | --- |
| Installed? | The expected checkout, environment, configuration and unit are in place. Record the actual activation state separately. |
| Ready to start? | Required offline checks passed for the requested features. Missing models, secrets, permission checks or an occupied port remain visible. |
| Running correctly? | Only an explicit start and a successful service-specific check can establish this. Offline verification reports `untested`. |

Write `installation-report.md` after installation or verification, in a private
directory outside Git. Include the selection, versions, changes, unchanged
resources, failed checks, blocked dependents and next actions. Return a nonzero
result when a requested service remains incomplete or blocked. Give the coding
agent short, sanitized diagnostics. Exclude credentials, environment
dumps, chat data, raw logs and private repository URLs containing tokens.

Example after preparing a replacement alongside a running service.

```text
OmniChat
  Installation   Installed. New system unit stopped and disabled.
  Readiness      Blocked. The current instance occupies port 8016.
  Live check     Untested.
  Preserved      Existing user service, checkout and chat data.
  Next action    Schedule cutover and verify the database path first.
```

## Verification on a clean machine

Save a restorable disk image after installing Ubuntu, creating the administrator
and setting up basic networking. Keep the image on separate storage. Use
synthetic data for tests. Restore the baseline between independent trials.

| Trial | Acceptance criterion |
| --- | --- |
| Fresh install | The selected profiles prepare their accounts, environments and units. Unselected services stay absent. No new service starts, including after a reboot. |
| Repeat, interrupt and extend | A second install makes no unnecessary changes. A rerun detects partial work. Adding a service leaves the first service intact. |
| Existing host | Compare unit states and checksums of existing configuration and sample data before and after preparation. Occupied ports and conflicting paths are reported. |
| Missing prerequisites | Test absent GPU, missing private Git access, missing models, invalid runtime assets and unavailable secrets. The report identifies the affected features without exposing secrets. |
| Access boundaries | Each service can use its own files. It cannot change its source, read the administrator's private files or access unrelated application data. Test the shared pool UID as one boundary. |
| Explicit activation | On the test machine, start selected units separately. Exercise a real request with synthetic data, stop and restart, then check boot behavior after deliberate enablement. |

Start with one complete path through OmniChat and a configured LLM endpoint.
Then cover a local GPU pool and the separate Sandbox Pool contract. Expand
profile coverage using the same acceptance tests.

## Later migration

Design migration after clean installs work. Inventory each running service
and agree a maintenance window. Stop the old writer before taking a consistent
backup and transferring application data. Preserve model stores. Update the
authorized client UID where necessary. Start the new service and verify
existing records and a new write before changing boot settings.

For OmniChat, account for SQLite, attachments and the loss of active temporary
sessions on restart. A successful response from an empty database does not
prove a successful migration. Keep the old installation available for rollback
and account for writes made after cutover. No installation command performs
this migration.
