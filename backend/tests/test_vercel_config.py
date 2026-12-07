"""Guards on the Vercel deployment files that nothing else would catch."""

import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
# Needed for Docker / local work but not inside the Vercel function.
LOCAL_ONLY = {"uvicorn", "alembic"}


def _name(requirement: str) -> str:
    return re.split(r"[\[<>=!~ ;]", requirement.strip(), maxsplit=1)[0].lower()


def test_root_requirements_match_backend_pyproject():
    pyproject = tomllib.loads((ROOT / "backend" / "pyproject.toml").read_text())
    declared = {
        _name(dep): dep.replace(" ", "")
        for dep in pyproject["project"]["dependencies"]
        if _name(dep) not in LOCAL_ONLY
    }
    lines = [
        line.strip()
        for line in (ROOT / "requirements.txt").read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]
    vercel = {_name(line): line.replace(" ", "") for line in lines}
    assert vercel == declared


def test_no_scheduler_dependency_left():
    text = (ROOT / "backend" / "pyproject.toml").read_text() + (ROOT / "requirements.txt").read_text()
    assert "apscheduler" not in text.lower()


def test_vercel_json_shape():
    config = json.loads((ROOT / "vercel.json").read_text())
    assert config["outputDirectory"] == "frontend/dist"
    assert config["rewrites"][0] == {"source": "/api/(.*)", "destination": "/api/index"}
    assert config["rewrites"][-1] == {"source": "/(.*)", "destination": "/index.html"}
    assert "api/index.py" in config["functions"]
    assert (ROOT / "api" / "index.py").is_file()
    # Hobby allows one run a day per cron.
    assert config["crons"] == [{"path": "/api/health", "schedule": "0 6 * * *"}]
    robots = [
        header
        for rule in config["headers"]
        if rule["source"] == "/(.*)"
        for header in rule["headers"]
    ]
    assert {"key": "X-Robots-Tag", "value": "noindex, nofollow"} in robots


def test_index_html_is_served_no_cache():
    config = json.loads((ROOT / "vercel.json").read_text())
    rule = next(
        rule for rule in config["headers"]
        if {"key": "Cache-Control", "value": "no-cache"} in rule["headers"]
    )
    pattern = re.compile("^" + rule["source"] + "$")
    for path in ("/", "/index.html", "/settings", "/tasks"):
        assert pattern.match(path), path
    for path in ("/assets/index-abc.js", "/api/v1/members", "/idle/waterfall.jpg"):
        assert not pattern.match(path), path


def test_robots_txt_disallows_everything():
    text = (ROOT / "frontend" / "public" / "robots.txt").read_text()
    assert "User-agent: *" in text
    assert "Disallow: /" in text


def test_frontend_has_no_secrets_or_absolute_api_urls():
    secret_names = re.compile(r"SUPABASE|SERVICE_ROLE|CRON_SECRET|DEVICE_COOKIE|PAIRING_TOKEN|VITE_")
    for path in (ROOT / "frontend" / "src").rglob("*.ts*"):
        assert not secret_names.search(path.read_text()), path
    client = (ROOT / "frontend" / "src" / "api" / "client.ts").read_text()
    assert 'baseURL: "/api/v1"' in client
