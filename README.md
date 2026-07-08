## AI Software Factory

**AI Software Factory** (`ai_factory`) is a Frappe v15 desk app that turns a plain-language
instruction into a supervised development pipeline: an AI CTO agent drafts a plan, Claude
Code implements it against a sandboxed target app, the changes are captured and tested, and
— for execution modes that call for it — built and deployed. Every step is logged to a
live dashboard and a runtime audit trail, and every run ends with a mandatory manual
frontend-review gate before it's considered accepted. Nothing is ever pushed to git or
deployed outside the target app path by this app.

Current version: **15.0.17**. See [`CHANGELOG.md`](CHANGELOG.md) for the full release history.

### Features

- **AI Command Center** — submit a CEO-style instruction, pick a target app (or create a
  new one on the spot), and choose an execution mode (Planning Only, Development, Review
  Only, Full Pipeline).
- **AI Factory Dashboard** — live pipeline view (AI CTO Agent → Claude Code Agent → Review
  & Test Agent → Deployment Agent → Final Result), streaming logs, a frontend validation
  checklist, and an auto-generated runtime audit report for every run.
- **New App Onboarding** — request an app that doesn't exist yet and the Factory scaffolds
  it (`bench new-app`), installs it on the site (`bench install-app`, skipped if already
  installed), and gives it a public Workspace — all through one controlled, argv-only
  command, never a shell string.
- **Safety by construction** — a hardcoded denylist of destructive commands, a path
  sandbox that keeps every write inside the target app (Frappe/ERPNext/AI Factory itself
  are never targetable), single-execution locking with cooperative (never mid-subprocess)
  cancellation, and MariaDB deadlock-safe retries on every state write.

### Requirements

| Dependency | Version | Notes |
|---|---|---|
| [Frappe Framework](https://github.com/frappe/frappe) | `~15.0.0` | Installed and managed by `bench` — not declared as a pip dependency, per Frappe app convention. |
| Python | `>=3.10` | Matches Frappe v15's own requirement. |
| MariaDB | as required by Frappe v15 | Used directly for deadlock/lock-wait-aware retries (`ai_factory.utils.db_retry`). |
| Redis | as required by Frappe v15 | Realtime dashboard updates (`frappe.publish_realtime`) and the background worker queue. |
| [Claude Code CLI](https://docs.claude.com/en/docs/claude-code) | latest | **Required for the Claude Code Agent step.** The app installs and the dashboard loads without it, but any execution mode beyond "Planning Only" needs the `claude` binary on the bench's `PATH`. Configurable via `AI Factory Settings.claude_code_command`. |

No other Frappe app is a hard dependency — `ai_factory` targets an app you point it at
(defaults to `ai_assistant` if present, but any app, including a brand-new one it creates,
works from v15.0.5 onward).

### Install (bench / self-hosted)

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app https://github.com/globcomqatar/ai_factory --branch main
bench --site $SITE_NAME install-app ai_factory
bench --site $SITE_NAME migrate
bench build --app ai_factory
bench restart   # or `bench start` in dev
```

Then open **AI Factory → AI Factory Settings** in the desk and configure at minimum:

- `bench_path`, `apps_path` — usually auto-detected on first load.
- `target_app_name` — the app AI Factory develops against by default.
- `claude_code_command` — defaults to `claude`; change if the CLI is installed elsewhere.
- `enable_claude_execution` / `enable_real_development` — both off by default; turn on
  deliberately once you've reviewed the safety settings above.

### Install on Frappe Cloud

Frappe Cloud installs apps straight from a Git repository — no local bench required.

1. **Push this repo somewhere Frappe Cloud can reach it** (a GitHub repository is the
   common case — see [Contributing](#contributing) below for how this repo itself is
   published).
2. In the Frappe Cloud dashboard, open your **Bench** (or create one) and go to
   **Apps → Add App**.
3. Paste `https://github.com/globcomqatar/ai_factory` (grant Frappe Cloud access to this
   private repo when prompted) and pick the branch to deploy (`main`).
4. Frappe Cloud will validate `pyproject.toml`/`requirements.txt` and add the app to the
   bench's build. Trigger a **Deploy** — this rebuilds the bench with `ai_factory` included.
5. Once the deploy finishes, go to your **Site → Apps** and click **Install** next to
   AI Factory. This is the Frappe Cloud equivalent of `bench install-app ai_factory` and
   runs the same migration.
6. **Claude Code CLI is not available on Frappe Cloud's managed infrastructure** — it has
   no shell access for installing arbitrary system binaries. On Frappe Cloud, AI Factory
   is usable for **Planning Only** mode (plan generation, no code execution) out of the
   box; anything that needs the Claude Code Agent step requires either a Private Bench
   plan with a custom Dockerfile step that installs the `claude` CLI, or self-hosting per
   the section above. Check your Frappe Cloud plan's capabilities before relying on the
   full pipeline in production.
7. Configure **AI Factory Settings** the same way as the self-hosted steps above, from the
   site's desk UI.

### Configuration reference

All runtime behavior is controlled from the single **AI Factory Settings** DocType —
paths, per-step enable/disable toggles, command timeouts, the blocked-command safety list
(hardcoded, not configurable), and execution-locking controls (`allow_parallel_executions`,
`allow_retry_failed_step`, `allow_cancel_execution`). See `CHANGELOG.md` for what changed
and why in each release.

### Contributing

This app uses `pre-commit` for code formatting and linting. Please [install pre-commit](https://pre-commit.com/#installation) and enable it for this repository:

```bash
cd apps/ai_factory
pre-commit install
```

Pre-commit is configured to use the following tools for checking and formatting your code:

- ruff
- eslint
- prettier
- pyupgrade

### License

mit
