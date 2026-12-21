# Omni Bootstrap

**Design proposal · 21 December 2026**

Omni Bootstrap prepares one Ubuntu machine for the Omni applications and pools
the operator selects. A successful installation leaves each new systemd service
**installed, stopped and disabled**. The operator decides when to start it.
Preparation leaves the existing instance and its data in place.

The first release targets Ubuntu 24.04 LTS on x86-64. It prepares OmniChat
for local text chat with an existing LLM Pool. Use one checkout for development
and service execution. Add a GPU pool and Sandbox Pool after this path works.
Keep migration, coding-agent accounts, OmniWatch, public routing and
SSH tunnels outside the first release.

## What the operator does

1. Start with a sudo-capable administrator account and system Python 3.
   Obtain the reviewed release as an archive or clone it with Git. Arrange
   read access to private projects under the administrator's account.
2. Select services in the terminal or supply a local machine file. Review
   accounts, directories, repositories, packages, units and conflicts.
3. Before the first privileged operation, [install the reviewed helper](#privileged-work).
   Approve the actual system changes in the helper. Git and dependency
   builds run under the administrator's account.
4. Read the report. Resolve missing prerequisites and rerun the same selection.
   Start services separately when the machine is ready.

### Try the read-only planner

Run from the repository as an ordinary user. Omit `--machine` for terminal
prompts. The [example](../examples/omni-chat.json) uses a placeholder model ID.
Use your own file outside Git to plan for a specific machine.

```sh
./setup.py plan --machine examples/omni-chat.json --show-files
```

`--show-files` prints the proposed environment file, unit and any port
override for a new checkout. The planner accepts unprivileged ports and
literal loopback or private IP addresses with an explicit LLM Pool port.
It checks local files and socket ownership without connecting to the pool.
Exit 3 means the current user's OmniChat service holds the selected port.
An unidentified listener gives exit 2. See [all results](#how-to-read-the-result).

Only `plan` is implemented. The remaining commands below describe the design.
No accounts, packages, checkouts, reports or units are created by the planner.

| Command | Contract |
| --- | --- |
| `plan` | Read local files, installed package metadata and the kernel's socket tables. No sudo, writes, downloads or connections to services. Mark inaccessible facts as unknown. |
| `install` | Recheck the plan, prepare selected services and run offline verification. Stop for fresh approval if the actions change. |
| `verify` | Inspect the installation without starting the app or changing its files. Use the helper for protected checks and tests as the service user. Without it, list skipped checks and return an incomplete result. |

## Service selection

Use only the Python standard library for planning. Validate terminal input
and machine files against the same schema. An empty selection makes no changes.

| Source | Owns |
| --- | --- |
| Omni Bootstrap | One data profile per service, account policy, package allowlist, paths, systemd templates, installation order and checks. |
| Each project | Its source, dependency manifests, runtime options, configuration schema and service-specific checks. |
| Local machine file | Selected services, requested features, ports, model names, endpoints and package policy. |
| Operator | Git authentication, secret values, model access, package approvals and activation. |

### Machine file version 1

This example prepares local chat alongside an existing installation. Replace
`my-local-model` with a chat model served by the selected LLM Pool.

```json
{
  "schema_version": 1,
  "package_mode": "check",
  "services": {
    "omni-chat": {
      "port": 8016,
      "model": "my-local-model",
      "features": {
        "voice": false,
        "web_search": false,
        "sandbox_tools": false,
        "temporary_chat": false
      }
    }
  },
  "endpoints": {
    "llm-pool": "http://127.0.0.1:8011"
  }
}
```

Reject unsupported versions, unknown keys, duplicate keys and wrong types.
Require a port, a model name and explicit feature choices for unattended
OmniChat setup. Validate their values and endpoint URLs before any writes.
Keep credentials, shell fragments, arbitrary paths and sudo commands out of
the selection.

A profile lists the requirements of each feature. Resolve each dependency to
a selected service or an existing endpoint. Report missing requirements for
each requested feature. Mark unsupported features as missing.
`false` means “skip setup”. Report any unrequested features already enabled
by the application. Leave them unchanged.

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
cannot isolate files, credentials or processes that share a UID.
Likewise, anyone who can edit a live checkout can affect the service that
executes it. Keep privileged installer inputs outside those checkouts.

| Proposed default | Ownership and use |
| --- | --- |
| `/srv/projects/<repo>` | Administrator-owned checkout and `.venv`. Give the service group read and traverse access (`0750` on the checkout). Keep `.git` private to the administrator (`0700`). |
| `/etc/<service>` | Root-managed environment file and restricted secret references. Project-specific settings may also live in the checkout. |
| `/var/lib/<service>` | Persistent service data, including databases and uploads. |
| `/run/<service>`, `/var/cache/<service>` | Runtime state and disposable caches for profiles that use them. |
| `/srv/models` | Later pool profiles use a read-only model store with separate writable caches. |

### Privileged work

The operator installs the helper once per approved release. Use trusted
system tools in an administrator session to copy a self-contained helper
with its profiles and templates into a new root-only staging directory.
Verify the staged file against the SHA-256 digest recorded during review
and kept beyond the control of checkout writers. Publish the file under
`/usr/local/lib/omni-bootstrap/<revision>/`. Keep the file and every parent
root-owned and protected against other writers. If verification fails,
leave the previous helper intact and stop privileged work.

Keep `setup.py` unprivileged. The operator invokes the installed helper via
sudo using its fixed path and `/usr/bin/python3 -I -B`. Use a clean environment
and absolute system commands. Treat all frontend input as untrusted. Derive
operations from the helper's own profiles. Allow only approved packages,
accounts, directories, environment files, units, installation records and
access checks. Never execute project code, Git, dependency builds or
agent-supplied commands as root.

The helper rechecks ownership, allowed paths and values at the point of use.
Refuse symlink traversal, unexpected owners, control characters and unit
specifier injection. Use protected parent directories for system writes.
Root may create and publish a checkout directory under `/srv/projects`.
Only the administrator writes inside it.

The helper recalculates and displays the plan before approval.
For unattended use, compare the plan digest with a root-owned approval for
that release and machine. A changed plan requires new approval. Coding agents
can diagnose a report and propose changes. A process sharing the administrator's
UID can still change that user's files or use their existing privileges.

## Installation sequence

1. **Inspect the host.** Check the OS, architecture, disk space, Python,
   accounts, paths, units and occupied ports. Distinguish an existing user
   service on the requested port from a conflicting system unit or data path.
   Block conflicting units, drop-ins and activation links before installation.
2. **Prepare the host.** Take the installation lock, recheck the plan and
   apply the [package policy](#ubuntu-packages). Create missing service
   accounts and directories only after checking for conflicts.
3. **Fetch code.** Clone as the administrator using their Git credentials.
   A first clone may resolve the default branch. Record the full commit ID
   and check the origin before publishing the checkout.
4. **Build the environment.** Create `.venv` at its final path. Use the
   project's manifest, available locks and pinned assets. Record the interpreter,
   dependency inputs and installed versions. Flag unpinned dependencies.
5. **Configure the service.** Generate missing settings for a new installation.
   Preserve existing files and report differences. Bind new listeners to
   loopback by default. Leave firewall and public access unchanged.
6. **Install the unit.** Render a reviewed system unit with explicit identity,
   working directory and absolute paths. Run `systemd-analyze verify` on the
   candidate before installation. Leave the new unit disabled and stopped.
   Preserve existing system and user units.
7. **Verify and report.** Check access as the service user, dependency metadata,
   configuration and unit state. Verify that existing workloads retain their
   activation state. Report any checks that still require a live start.

### Ubuntu packages

`package_mode` defaults to `check`. On existing machines, list missing
packages for separate maintenance. Skip APT changes entirely. Continue
independent preparation where safe.

On a clean machine the operator can select `fresh`. Skip APT when all
requirements are present. Only `git` and `python3-venv` may be requested
from the Ubuntu archive. Simulate the transaction with cached lists and
show all dependencies. With approval, refresh the lists and repeat the
simulation before final approval.
Allow only new packages. Defer upgrades, removals, daemon installs, driver
changes, new sources and uncertain transactions. If an existing deployment
is detected, use check-only behavior and report why.

An [APT simulation](https://manpages.ubuntu.com/manpages/noble/man8/apt-get.8.html)
does not lock package state. Ubuntu 24.04 can
[restart affected services](https://discourse.ubuntu.com/t/needrestart-changes-in-ubuntu-24-04-service-restarts/44671)
during package installation.

### Reruns and interrupted work

Hold one host-wide lock for the entire install, including unprivileged work.
A concurrent installer exits without changes. Keep a root-owned, secret-free
record in `/var/lib/omni-bootstrap/<service>.json` readable by `plan`.
Include the profile version, initial revision, paths, resource identities
and checksums of generated non-secret files.

Record intent before each system change and the result afterwards. Write
both updates atomically. On retry, compare the record with the host. Retry a
pending creation if its target is absent. Require evidence of ownership if
it exists. For example, include a unique recorded creation ID in a new
account's comment and verify its UID, group, shell, home and memberships.
Stop on ambiguity. A matching name or pending intent alone is insufficient.

| Situation | Action on rerun |
| --- | --- |
| Interrupted clone | Retry in a fresh recorded staging directory. Publish a verified clone by renaming its directory under the root-owned parent without replacing an existing entry. Preserve partial work for inspection. |
| Interrupted environment build | Record the build start under the administrator's account. Write a completion marker with manifest and lock hashes only after success. Rebuild only a known incomplete, unused environment. Leave an unknown `.venv` untouched. |
| Development checkout | Read Git state without updating the index. Report branch changes, current commit and local edits as information. Never pull, reset or switch branches. Block an unexpected origin or stale environment. |
| Changed unit, configuration or data path | Preserve the resource. Block readiness on incompatible changes. Never recursively change ownership of existing data. |
| Service already enabled or active | Preserve its unit, environment, checkout and data. Report pending changes separately. Removing a selection never uninstalls anything. |

Run dependency builds without sudo or an inherited SSH agent. Set
`GIT_TERMINAL_PROMPT=0` during builds. Use wheels for index packages unless
the profile names a source build. Check access to OmniChat's pinned
`realtime-asr-engine` dependency even when voice setup was skipped. Builds
retain the administrator's file permissions. A version list alone cannot
guarantee a repeatable build.

Keep a matching installation unchanged, including its record. A failed
prerequisite blocks only the affected service and its dependents. Stop all
affected changes if a shared safety check fails.

## First profile · OmniChat

Configure the system unit to run one Uvicorn process from the checkout root.
Use its absolute `.venv/bin/python` path with
`-m uvicorn app.main:app --host 127.0.0.1 --port <port> --no-proxy-headers`.
The Uvicorn port must match `loopback_port`. Have systemd load the root-owned
`/etc/omni-chat/omni-chat.env` with `EnvironmentFile=`.

| Input | Where OmniChat reads it |
| --- | --- |
| LLM Pool URL and explicit model name | `OMNICHAT_LLM_POOL_URL` and `OMNICHAT_MODEL` in the environment file. |
| Database | Set `OMNICHAT_CHAT_DB=/var/lib/omni-chat/chats.sqlite3` in the same file. Attachments go in `chats.sqlite3.files` alongside it. |
| Application settings | The checkout's `config/settings.json` with overrides from `config/local.json`. |

On a new checkout, the installer writes `config/local.json` as the administrator
only when supported overrides are needed, such as a custom port. Never store
secrets there. Preserve existing files. Compare the effective settings with
the selection and report conflicting keys without their values.
Check JSON and supported fields without importing the application. Leave
startup validation to the live test.

The [LLM client](https://github.com/Bobcat/omni-chat/blob/1dd019d/app/upstreams/llm/client.py)
uses LLM Pool's model administration and responses APIs without an
authorization header. Use loopback or an operator-protected private connection.
Check reachability and model availability during the live test.

| Requested feature | Check before reporting readiness |
| --- | --- |
| Voice chat | Check ASR and `live.rolling.vad.venv`. OmniChat creates an ASR client by default and has no voice-off switch. If ASR needs a token, block voice setup until the app supports a protected source for `asr_pool.token`. |
| Web search | Require a supported, protected key source. Never copy a key from the administrator's home into the checkout. |
| Sandbox tools | Require the selected tool switches, compatible pool and authorized client UID. Preserve any existing authorization. |
| Temporary Chat | Check `temporary_chat.enabled`, a loopback LLM Pool host (`127.0.0.1` or `::1`) and a local model. Reject incompatible selections before installation. |

Use `User=omni-chat`, `Group=omni-chat`, `ProtectHome=yes`,
`ProtectSystem=strict`, `NoNewPrivileges=yes`, `PrivateTmp=yes` and
`UMask=0077`. Let `StateDirectory=omni-chat` create missing state at first
start. [systemd can change ownership recursively](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html#RuntimeDirectory=)
on a mismatched directory. Block an unmanaged state path before placing the
unit. Check database and attachment creation after explicit activation.

## Later profiles

Keep drivers, GPU backend builds, model downloads and sandbox image builds
with their projects or the operator. Bootstrap installs the service and
checks the supplied prerequisites. Require a clean-machine test for each profile.

| Project | First profile requirements and exceptions |
| --- | --- |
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
LLM Workbench before enabling their profiles.

### GPU pools

Use the project's supported settings path, such as `LLM_POOL_SETTINGS_PATH`.
Check GPU access, driver, runtime executables and models as `ai-pools`.
Report missing assets separately from an unsafe owner, service-writable code
or reference to a developer's home. A successful Python dependency install
alone does not establish a working backend.

### Sandbox Pool

Follow the [Sandbox Pool installation contract](https://github.com/Bobcat/sandbox-pool/blob/f45cae91fcdb1d3261eeae9ceffa015f2070535f/docs/local-pool.md).
Pin a compatible launcher, original project unit and OmniChat client.
Verify the unit and asset hashes against the pinned project release before
installation. Keep the launcher and assets root-owned under
`/usr/local/lib/sandbox-pool`. Generate `host-net.txt` on the target host.
Stop on missing assets or hash mismatches.

Require a dedicated account without supplementary groups. Check for one
non-overlapping range of 65,536 IDs in each of `/etc/subuid` and `/etc/subgid`.
The `SANDBOX_POOL_APP_UID` in `/etc/sandbox-pool.conf` must differ from root and
the pool UID. Inspect an existing pool read-only. Defer a client UID change
to cutover. Verify the unit's isolation settings offline. Test volatile mounts,
cgroup delegation, client access and cleanup on an isolated live installation.

## How to read the result

| Question | Evidence |
| --- | --- |
| Installed? | The expected checkout, environment, configuration and unit are in place. Record the actual activation state separately. |
| Ready to start? | Required offline checks passed for the requested features. Missing models, secrets, permission checks or an occupied port remain visible. |
| Running correctly? | An explicit start and a successful service-specific check. Offline verification reports `untested`. |

Write `installation-report.md` after installation or verification under
`~/.local/state/omni-bootstrap/` (directory `0700`, file `0600`). Include
the selection, versions, changes, preserved resources and next steps. Give
each check a stable ID and a result. Use installer-written messages and
validated fields. Exclude credentials, environment dumps, private content
and raw tool output. Discard raw logs by default.

Report each service separately. The first matching row sets the exit status.

| Exit | Result | Example |
| --- | --- | --- |
| 1 | Unsafe or failed | Wrong owner, bad hash or failed operation. Stop affected work. |
| 2 | Invalid or incomplete check | Bad input, lock held, changed approval or skipped required access check. |
| 4 | Missing requirement | A requested model name, package, secret, feature implementation or Git access is missing. |
| 3 | Awaiting cutover | A known existing installation holds the port or pool authorization. |
| 0 | Complete for this command | All required checks passed. Unrequested features and pending live tests do not count as failures. |

A read-only plan can leave privileged facts unknown. Full verification
requires those checks. An unidentified port owner needs investigation
and leaves verification incomplete (exit 2).

Example after preparing a replacement alongside a running service.

```text
OmniChat
  Installation   Installed. New system unit stopped and disabled.
  Readiness      Awaiting cutover. The current instance occupies port 8016.
  Live check     Untested.
  Preserved      Existing user service, checkout and chat data.
  Next action    Verify the database path and schedule cutover.
  Exit status    3
```

## Acceptance tests

Save a restorable image of a clean Ubuntu machine with basic networking and
an administrator account. Use synthetic data. Restore the image between
independent trials.

| Trial | Expected result |
| --- | --- |
| Selection and plan | Reject unknown keys, missing feature choices and malformed values. Show missing requirements. Confirm no writes, sudo or service connections. |
| Fresh install | Prepare OmniChat with a custom port. Verify the JSON override matches the unit. Leave unselected services absent. Full verification returns 0. The unit stays disabled and inactive across reboot. |
| Explicit activation | Start on the test machine. Check database and attachment paths, send a chat request to a test pool, then test restart and deliberate enablement. |
| Repeat and develop | A second install preserves managed files and record timestamps. A branch switch and local edit survive verification. A dependency change flags a stale environment. Preserve an enabled unit when the profile changes. |
| Interrupt and retry | Interrupt after account creation, during clone and during the environment build. Retry without taking over unknown resources. A concurrent installer exits before writing. |
| Ownership and access | Foreign accounts, units and state stay untouched. The service reads its code, cannot write code or its environment, and cannot read Git metadata, private home files or unrelated data. |
| Helper | Tamper with the staged release and the editable checkout separately. Reject a bad digest. Checkout edits cannot change installed helper code. Reject unknown operations, path escapes, symlinks, newlines and unit specifiers before writes. |
| Existing host | Run a user service on 8016. Preserve its PID, start time, activation state, data checksums and existing pool authorization. Run no package transaction. Preserve existing overrides and flag port mismatches. With all other checks passed, return 3. |
| Mixed results | Combine a ready service, a missing requirement and an unrequested feature in a fixture. Return 4. Inject a token URL and instructions into tool output. Neither reaches the report. |

For later profiles, test adding a service, shared pool access, missing models
and drivers, invalid sandbox assets and the isolated live checks above.

## Later migration

Design migration after clean installs work. Inventory each running service
and agree a maintenance window. Stop the old writer before taking a consistent
backup and transferring application data. Preserve model stores. Drain
sandbox jobs before changing the authorized client UID. Start the new service
and verify existing records and a new write before changing boot settings.

For OmniChat, transfer SQLite and the matching attachments together. Review
local overrides, unit settings and shared queue permissions. A restart ends
active temporary sessions. Keep the old installation available for rollback
and account for writes made after cutover. No installation command performs
this migration.
