#!/usr/bin/env python3
"""Cross-platform task runner for CivicShield (Windows, macOS, Linux).

Usage:  py tasks.py <task>        (Windows)
        python3 tasks.py <task>   (macOS/Linux; `make <task>` is a shortcut)

Standard library only, so it runs before `setup` has created the venv.
AWS/CDK calls always use profile `civicshield` in ap-south-1. Credentials
exported as AWS_ACCESS_KEY_ID etc. are ignored on purpose, so another AWS
account can never be used by accident. To use a differently named local
profile, set CIVICSHIELD_AWS_PROFILE.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
IS_WINDOWS = os.name == "nt"
PY_VERSION = "3.12"
REGION = "ap-south-1"
TAGS = {"project": "civicshield", "env": "demo", "owner": "faisal"}
_ENV_CREDENTIALS = ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN")

# Per-user install locations checked when a tool is not on PATH (no-admin installs).
_FALLBACK_DIRS = (Path.home() / ".local" / "bin", Path.home() / ".local" / "node" / "bin")

INSTALL_HINTS = {
    "aws": "AWS CLI v2: https://aws.amazon.com/cli/  (Windows: winget install Amazon.AWSCLI)",
    "cdk": "AWS CDK v2: npm install -g aws-cdk  (needs Node LTS: winget install OpenJS.NodeJS.LTS)",
    "uv": "uv: https://docs.astral.sh/uv/  (Windows: winget install astral-sh.uv)",
}


def venv_python(windows: bool = IS_WINDOWS) -> Path:
    """Interpreter inside .venv: Scripts\\python.exe on Windows, bin/python elsewhere."""
    return VENV / "Scripts" / "python.exe" if windows else VENV / "bin" / "python"


VENV_PY = venv_python()


def build_env(base: Mapping[str, str]) -> dict[str, str]:
    """Environment for every subprocess: pinned profile/region, venv first on PATH.

    The venv on PATH lets cdk.json use a plain `python infra/app.py` on every OS.
    """
    env = {k: v for k, v in base.items() if k not in _ENV_CREDENTIALS}
    env["AWS_PROFILE"] = base.get("CIVICSHIELD_AWS_PROFILE", "civicshield")
    env["AWS_REGION"] = env["AWS_DEFAULT_REGION"] = REGION
    env["AWS_PAGER"] = ""
    env["PYTHONUTF8"] = "1"
    # venv first (so `python` is the venv), per-user tool dirs last (jsii needs `node`).
    extra = [str(d) for d in _FALLBACK_DIRS if d.is_dir()]
    env["PATH"] = os.pathsep.join([str(VENV_PY.parent), base.get("PATH", ""), *extra])
    return env


ENV = build_env(os.environ)


def tool(name: str, required: bool = True) -> str | None:
    """Full path of an executable; handles .exe/.cmd (e.g. cdk.cmd) on Windows."""
    found = shutil.which(name)
    for d in _FALLBACK_DIRS:
        if found:
            break
        found = shutil.which(name, path=str(d))
    if not found and required:
        sys.exit(f"'{name}' not found on PATH. Install it -> {INSTALL_HINTS.get(name, name)}")
    return found


def run(*cmd: str, check: bool = True, capture: bool = False, echo: bool = True) -> str:
    if echo:
        print("+", " ".join(cmd), flush=True)
    res = subprocess.run(
        cmd,
        cwd=ROOT,
        env=ENV,
        capture_output=capture,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check and res.returncode != 0:
        if capture:
            sys.stderr.write(res.stderr or "")
        sys.exit(res.returncode)
    return (res.stdout or "").strip()


def need_venv() -> str:
    if not VENV_PY.exists():
        sys.exit("No .venv yet. Run setup first (py tasks.py setup / make setup).")
    return str(VENV_PY)


def _venv_version() -> str | None:
    if not VENV_PY.exists():
        return None
    code = "import sys; print('%d.%d' % sys.version_info[:2])"
    return run(str(VENV_PY), "-c", code, capture=True, echo=False)


def _python312() -> list[str]:
    """A Python 3.12 command for `-m venv` when uv is not installed."""
    if sys.version_info[:2] == (3, 12):
        return [sys.executable]
    if IS_WINDOWS and shutil.which("py"):
        probe = subprocess.run(["py", f"-{PY_VERSION}", "-c", "pass"], capture_output=True)
        if probe.returncode == 0:
            return ["py", f"-{PY_VERSION}"]
    exe = shutil.which(f"python{PY_VERSION}")
    if exe:
        return [exe]
    sys.exit(
        f"Python {PY_VERSION} not found. Easiest fix: install uv and re-run setup "
        f"(it downloads {PY_VERSION} automatically). {INSTALL_HINTS['uv']}"
    )


# ---------------------------------------------------------------- secret scanning
# Patterns are assembled from pieces so this file never matches itself.
SECRET_PATTERNS = {
    "AWS access key ID": re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    "AWS secret key assignment": re.compile(r"(?i)aws_secret_access_key\s*[=:]\s*\S{20,}"),
    "private key": re.compile("-----BEGIN [A-Z ]*" + "PRIVATE KEY-----"),
    "GitHub token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{40,})\b"),
}
BLOCKED_FILES = re.compile(
    r"(?i)(^|/)(\.env(\.[^/]*)?|[^/]*\.(pem|key|p12|pfx)|[^/]*credentials[^/]*\.csv"
    r"|\.aws/credentials|settings\.local\.json)$"
)
_HOOK_MARKER = "civicshield-secret-scan"


def find_secrets(path: str, text: str) -> list[str]:
    """Problems for one file: a blocked file name, or secret-looking content."""
    problems = [f"{path}: file type must never be committed"] if BLOCKED_FILES.search(path) else []
    for lineno, line in enumerate(text.splitlines(), 1):
        problems += [f"{path}:{lineno}: {name}" for name, rx in SECRET_PATTERNS.items()
                     if rx.search(line)]  # fmt: skip
    return problems


def _install_pre_commit_hook() -> None:
    hooks = ROOT / ".git" / "hooks"
    if not hooks.is_dir():
        return
    hook = hooks / "pre-commit"
    if hook.exists() and _HOOK_MARKER not in hook.read_text(errors="replace"):
        print(f"Existing {hook} left untouched; add `tasks.py scan-secrets --staged` to it.")
        return
    py, script = VENV_PY.as_posix(), (ROOT / "tasks.py").as_posix()
    body = (
        f"#!/bin/sh\n# {_HOOK_MARKER}: installed by `tasks.py setup`; blocks secrets.\n"
        f'PY="{py}"\n'
        'if [ ! -x "$PY" ]; then echo "pre-commit: .venv missing, run setup"; exit 1; fi\n'
        f'exec "$PY" "{script}" scan-secrets --staged\n'
    )
    # open(newline=) rather than write_text(newline=): tasks.py must run on Python < 3.10 too.
    with open(hook, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(body)
    hook.chmod(0o755)
    print(f"Installed secret-scan pre-commit hook: {hook}")
    _install_commit_msg_hook()


_COAUTHOR_MARKER = "civicshield-no-ai-coauthor"
# Rejects AI co-author/attribution lines in commit messages (see CLAUDE.md "Git authorship").
AI_ATTRIBUTION = re.compile(
    r"^\s*(co-authored-by:.*(claude|anthropic)|.*generated with \[?claude code)", re.I | re.M
)


def _install_commit_msg_hook() -> None:
    hook = ROOT / ".git" / "hooks" / "commit-msg"
    if not hook.parent.is_dir():
        return
    if hook.exists() and _COAUTHOR_MARKER not in hook.read_text(errors="replace"):
        print(f'Existing {hook} left untouched; add `tasks.py check-commit-msg "$1"` to it.')
        return
    py, script = VENV_PY.as_posix(), (ROOT / "tasks.py").as_posix()
    body = (
        f"#!/bin/sh\n# {_COAUTHOR_MARKER}: installed by `tasks.py setup`; blocks AI co-authors.\n"
        f'PY="{py}"\n'
        'if [ ! -x "$PY" ]; then echo "commit-msg: .venv missing, run setup"; exit 1; fi\n'
        f'exec "$PY" "{script}" check-commit-msg "$1"\n'
    )
    with open(hook, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(body)
    hook.chmod(0o755)
    print(f"Installed no-AI-co-author commit-msg hook: {hook}")


def _aws_account(aws: str) -> str:
    arn = run(aws, "sts", "get-caller-identity", "--query", "Arn", "--output", "text", capture=True)
    if arn.endswith(":root"):
        sys.exit("STOP: these are root-user credentials. Use your IAM user profile.")
    return arn.split(":")[4]


# ---------------------------------------------------------------- tasks
def task_setup() -> None:
    """Create .venv (Python 3.12) and install dev dependencies. Safe to re-run."""
    req = str(ROOT / "requirements-dev.txt")
    current = _venv_version()
    if current and current != PY_VERSION:
        sys.exit(f".venv uses Python {current}, need {PY_VERSION}. Delete .venv and re-run setup.")
    uv = tool("uv", required=False)
    if uv:
        if not current:
            run(uv, "venv", "--python", PY_VERSION, str(VENV))
        run(uv, "pip", "install", "--python", str(VENV_PY), "-r", req)
    else:
        if not current:
            run(*_python312(), "-m", "venv", str(VENV))
        run(str(VENV_PY), "-m", "ensurepip", "--upgrade", capture=True)
        run(str(VENV_PY), "-m", "pip", "install", "--upgrade", "pip")
        run(str(VENV_PY), "-m", "pip", "install", "-r", req)
    _install_pre_commit_hook()
    print(f"\nReady. Interpreter: {VENV_PY}")


def task_scan_secrets() -> None:
    """Block secrets: scans tracked files (or staged ones with --staged)."""
    if "--staged" in sys.argv:
        args = ["diff", "--cached", "--name-only", "--diff-filter=ACMR"]
    else:
        args = ["ls-files"]
    paths = run("git", *args, capture=True, echo=False).splitlines()
    problems: list[str] = []
    for path in paths:
        # Read what git will store (the index), not the working copy.
        blob = subprocess.run(["git", "show", f":{path}"], cwd=ROOT, capture_output=True)
        problems += find_secrets(path, blob.stdout.decode("utf-8", errors="replace"))
    if problems:
        print("Possible secrets found; commit/push blocked:", *problems, sep="\n  ")
        print("Remove them (keep secrets in SSM Parameter Store or ~/.aws), then retry.")
        sys.exit(1)
    print(f"scan-secrets: {len(paths)} file(s) clean")


def task_check_commit_msg() -> None:
    """Reject a commit message with a Claude/Anthropic co-author line (commit-msg hook)."""
    args = _extra_args()
    if len(args) != 1:
        sys.exit("usage: py tasks.py check-commit-msg <message-file>")
    text = Path(args[0]).read_text(encoding="utf-8", errors="replace")
    body = "\n".join(line for line in text.splitlines() if not line.startswith("#"))
    if AI_ATTRIBUTION.search(body):
        sys.exit("Commit blocked: remove the Claude/Anthropic co-author line (see CLAUDE.md).")


def task_test() -> None:
    """Run the pytest suite with coverage (fails under 80% on src/)."""
    run(need_venv(), "-m", "pytest", "--cov=src", "--cov-report=term", "--cov-fail-under=80",
        *_extra_args())  # fmt: skip


def task_lint() -> None:
    """Check style with ruff + black (no changes)."""
    py = need_venv()
    run(py, "-m", "ruff", "check", ".")
    run(py, "-m", "black", "--check", ".")


def task_fmt() -> None:
    """Auto-fix style with ruff + black."""
    py = need_venv()
    run(py, "-m", "ruff", "check", "--fix", ".")
    run(py, "-m", "black", ".")


def task_cost() -> None:
    """Month-to-date cost report (credits excluded)."""
    run(need_venv(), str(ROOT / "scripts" / "cost_report.py"))


DATA_STACK = "CivicShield-Data"


def _cdk(*args: str) -> None:
    tool("node")  # jsii (Python CDK) needs Node; fail early with an install hint
    run(tool("cdk"), *args)


def task_build_graph() -> None:
    """Regenerate data/static/graph.json from wards.json."""
    run(need_venv(), str(ROOT / "scripts" / "build_graph.py"))


def task_synth() -> None:
    """Synthesize all CDK stacks into cdk.out (no AWS changes)."""
    need_venv()
    _cdk("synth", "--quiet")


def task_diff() -> None:
    """Show what a deploy would change (read-only)."""
    need_venv()
    _cdk("diff")


def task_seed() -> None:
    """Upload data/static/*.json to the data bucket (static/)."""
    run(need_venv(), str(ROOT / "scripts" / "seed_static.py"))


def task_deploy_data() -> None:
    """Deploy the data stack (S3, DynamoDB, SSM), then seed static data."""
    need_venv()
    _cdk("deploy", DATA_STACK, "--require-approval", "never")
    task_seed()


ML_STACK = "CivicShield-ML"


def _extra_args() -> list[str]:
    """Arguments after the task name, passed through to the script
    (e.g. `py tasks.py invoke --scenario clear`)."""
    return sys.argv[2:]


def task_train() -> None:
    """Generate the synthetic dataset and train the XGBoost model locally."""
    py = need_venv()
    run(py, str(ROOT / "ml" / "generate_dataset.py"))
    run(py, str(ROOT / "ml" / "train.py"), *_extra_args())


def task_evaluate() -> None:
    """Score the committed model on a fresh hold-out set; redraw the confusion matrix."""
    run(need_venv(), str(ROOT / "ml" / "evaluate.py"), *_extra_args())


def task_train_sagemaker() -> None:
    """SageMaker training job (quota-checked; dry run unless --yes)."""
    run(need_venv(), str(ROOT / "ml" / "launch_training_job.py"), *_extra_args())


def task_upload_model() -> None:
    """Pack the committed model as model.tar.gz and upload it to S3 (idempotent)."""
    run(need_venv(), str(ROOT / "ml" / "package_model.py"))


def task_deploy_ml() -> None:
    """Upload the model, then deploy the SageMaker serverless endpoint stack."""
    task_upload_model()
    _cdk("deploy", ML_STACK, "--require-approval", "never", *_extra_args())


def task_invoke() -> None:
    """Invoke the endpoint with all 30 wards; check vs local model; time it."""
    run(need_venv(), str(ROOT / "scripts" / "invoke_endpoint.py"), *_extra_args())


PIPELINE_STACK = "CivicShield-Pipeline"


def _ops(*args: str) -> None:
    run(need_venv(), str(ROOT / "scripts" / "ops.py"), *args)


def task_deploy_pipeline() -> None:
    """Deploy the pipeline stack (IoT, Lambdas, Step Functions, scheduler, SNS)."""
    need_venv()
    _cdk("deploy", PIPELINE_STACK, "--require-approval", "never", *_extra_args())


def task_cycle() -> None:
    """Run one prediction cycle now and print its summary."""
    run(need_venv(), str(ROOT / "scripts" / "run_cycle_once.py"))


def task_demo_on() -> None:
    """Enable the 15-minute prediction schedule + 5-minute model keep-warm (demo only)."""
    _ops("demo", "on")


def task_demo_off() -> None:
    """Disable the 15-minute prediction schedule and the model keep-warm."""
    _ops("demo", "off")


def task_simulate() -> None:
    """Publish simulated sensor readings: simulate <clear|moderate|heavy|cloudburst> [WARD..]."""
    _ops("simulate", *(_extra_args() or ["cloudburst"]))


def task_subscribe() -> None:
    """Subscribe an email address to flood alerts: subscribe you@example.com."""
    if len(_extra_args()) != 1:
        sys.exit("usage: py tasks.py subscribe you@example.com")
    _ops("subscribe", *_extra_args())


def task_alert_sender() -> None:
    """HTML alert emails via SES: alert-sender you@example.com [https://dashboard-url]."""
    if len(_extra_args()) not in (1, 2):
        sys.exit("usage: py tasks.py alert-sender you@example.com [https://dashboard-url]")
    _ops("alerts", *_extra_args())


API_STACK = "CivicShield-Api"
WEB_STACK = "CivicShield-Web"
MONITORING_STACK = "CivicShield-Monitoring"
# The CloudFront WEB_STACK is opt-in (needs AWS account verification).
AWS_STACKS = (DATA_STACK, ML_STACK, PIPELINE_STACK, API_STACK, MONITORING_STACK)


def _npm() -> str:
    return tool("npm")  # npm.cmd on Windows


def task_api_key() -> None:
    """Create the dashboard demo key in SSM (SecureString) if missing; print it."""
    run(need_venv(), str(ROOT / "scripts" / "api_key.py"), *_extra_args())


def task_deploy_api() -> None:
    """Deploy the HTTP API stack; make sure the demo key exists."""
    need_venv()
    _cdk("deploy", API_STACK, "--require-approval", "never", *_extra_args())
    task_api_key()


def task_web_build() -> None:
    """Build the React dashboard into web/dist (npm ci + vite build)."""
    web = ROOT / "web"
    npm = _npm()
    if not (web / "node_modules").is_dir():
        subprocess.run([npm, "ci", "--no-fund", "--no-audit"], cwd=web, env=ENV, check=True)
    subprocess.run([npm, "run", "build"], cwd=web, env=ENV, check=True)


def task_deploy_web() -> None:
    """CloudFront hosting (needs AWS account verification): build + deploy S3 + CloudFront."""
    need_venv()
    task_web_build()
    _cdk("deploy", WEB_STACK, "-c", "hosting=cloudfront", "--require-approval", "never",
         *_extra_args())  # fmt: skip
    task_url()


def task_deploy_monitoring() -> None:
    """Deploy the CloudWatch dashboard + alarms."""
    need_venv()
    _cdk("deploy", MONITORING_STACK, "--require-approval", "never", *_extra_args())


def task_destroy() -> None:
    """DELETE everything (asks to type "destroy"): destroy [--yes] [--bootstrap]."""
    run(need_venv(), str(ROOT / "scripts" / "destroy.py"), *_extra_args())


def task_teardown_check() -> None:
    """List any CivicShield resource still present (read-only)."""
    run(need_venv(), str(ROOT / "scripts" / "teardown_check.py"), check=False)


def task_diagram() -> None:
    """Redraw docs/architecture.png."""
    run(need_venv(), str(ROOT / "scripts" / "draw_architecture.py"))


def task_build_cells() -> None:
    """Regenerate the dashboard's approximate ward shapes from wards.json."""
    run(need_venv(), str(ROOT / "scripts" / "build_cells.py"))


def task_vercel_config() -> None:
    """Write web/vercel.json (static build + /api/* proxy to the deployed HTTP API)."""
    run(need_venv(), str(ROOT / "scripts" / "vercel_config.py"))


def task_web_dev() -> None:
    """Run the dashboard locally (http://localhost:5173) against the deployed API."""
    aws = tool("aws")
    domain = run(aws, "cloudformation", "describe-stacks", "--stack-name", API_STACK,
                 "--query", "Stacks[0].Outputs[?OutputKey=='ApiDomain'].OutputValue",
                 "--output", "text", capture=True)  # fmt: skip
    web = ROOT / "web"
    if not (web / "node_modules").is_dir():
        subprocess.run([_npm(), "ci", "--no-fund", "--no-audit"], cwd=web, env=ENV, check=True)
    env = {**ENV, "VITE_API_TARGET": f"https://{domain}"}
    print(f"API: https://{domain}  ->  open http://localhost:5173  (Ctrl+C to stop)")
    subprocess.run([_npm(), "run", "dev"], cwd=web, env=env, check=False)


def task_url() -> None:
    """Print the API URL (and the CloudFront URL if that stack is deployed)."""
    aws = tool("aws")
    run(aws, "cloudformation", "describe-stacks", "--stack-name", API_STACK, "--query",
        "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue", "--output", "text")  # fmt: skip
    run(aws, "ssm", "get-parameter", "--name", "/civicshield/web/url", "--query",
        "Parameter.Value", "--output", "text", check=False)  # fmt: skip


def task_deploy() -> None:
    """Deploy all AWS stacks from a fresh clone: data, model, pipeline, API, demo key."""
    need_venv()
    task_web_build()
    _cdk("deploy", DATA_STACK, "--require-approval", "never")
    task_seed()
    task_upload_model()
    _cdk("deploy", *AWS_STACKS[1:], "--require-approval", "never", "--concurrency", "2")
    task_api_key()
    task_vercel_config()
    print("\nAWS is up. Dashboard: Vercel builds web/ on every push to main (see README).")


def task_sim_setup() -> None:
    """Optional laptop simulator: key + CSR, deploy pipeline (issues cert), fetch cert."""
    py = need_venv()
    run(py, str(ROOT / "scripts" / "iot_setup.py"), "keys")
    task_deploy_pipeline()
    run(py, str(ROOT / "scripts" / "iot_setup.py"), "fetch")


def task_sim() -> None:
    """Optional laptop MQTT/TLS simulator: sim --scenario cloudburst [--wards ..]."""
    run(need_venv(), str(ROOT / "simulator" / "sensor_sim.py"), *_extra_args())


def task_preflight() -> None:
    """Read-only checks: identity, budget, CDK bootstrap, local tools."""
    aws = tool("aws")
    acct = _aws_account(aws)
    print(f"account {acct}  profile {ENV['AWS_PROFILE']}  region {REGION}")
    query = "Budgets[].[BudgetName,BudgetLimit.Amount,CostTypes.IncludeCredit]"
    run(aws, "budgets", "describe-budgets", "--account-id", acct, "--query", query,
        "--output", "text")  # fmt: skip
    run(aws, "cloudformation", "describe-stacks", "--stack-name", "CDKToolkit",
        "--query", "Stacks[0].StackStatus", "--output", "text", check=False)  # fmt: skip
    for name in ("git", "node", "cdk", "uv"):
        print(f"{name:5} {tool(name, required=False) or 'MISSING'}")
    print(f"venv  Python {_venv_version() or 'MISSING (run setup)'}")


def task_bootstrap() -> None:
    """One-time CDK bootstrap of ap-south-1 (already done for this account)."""
    tags = [arg for k, v in TAGS.items() for arg in ("--tags", f"{k}={v}")]
    run(tool("cdk"), "bootstrap", f"aws://{_aws_account(tool('aws'))}/{REGION}", *tags)


# task_demo_on -> "demo-on"
TASKS: dict[str, Callable[[], None]] = {
    name[5:].replace("_", "-"): fn for name, fn in globals().items() if name.startswith("task_")
}


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] not in TASKS:
        if len(argv) >= 2:
            print(f"Unknown task: {argv[1]}\n", file=sys.stderr)
        print(__doc__)
        print("Tasks:")
        for name, fn in TASKS.items():
            print(f"  {name:16} {(fn.__doc__ or '').splitlines()[0]}")
        return 0 if len(argv) < 2 else 1
    TASKS[argv[1]]()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
