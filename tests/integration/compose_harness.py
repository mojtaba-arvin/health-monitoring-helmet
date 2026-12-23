from __future__ import annotations

import shutil
import subprocess
import uuid
from pathlib import Path
from subprocess import PIPE, CompletedProcess, Popen

COMPOSE_FILE = Path(__file__).with_name("compose.yaml")


def docker_compose_available() -> bool:
    if shutil.which("docker") is None:
        return False
    for command in (["docker", "compose", "version"], ["docker", "info"]):
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        if result.returncode != 0:
            return False
    return True


class ComposeHarness:
    """Run isolated Compose projects and remove all project-owned resources."""

    def __init__(self, project_name: str | None = None) -> None:
        self.project_name = project_name or f"helmet-it-{uuid.uuid4().hex[:12]}"

    def command(self, *args: str) -> list[str]:
        return [
            "docker",
            "compose",
            "--project-name",
            self.project_name,
            "--file",
            str(COMPOSE_FILE),
            *args,
        ]

    def run(
        self,
        *args: str,
        timeout: int = 60,
        check: bool = True,
    ) -> CompletedProcess[str]:
        return subprocess.run(
            self.command(*args),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=check,
        )

    def up(self, *services: str, profile: str | None = None) -> CompletedProcess[str]:
        prefix = ("--profile", profile) if profile else ()
        return self.run(*prefix, "up", "-d", "--wait", *services, timeout=180)

    def exec(
        self,
        service: str,
        *command: str,
        timeout: int = 30,
    ) -> CompletedProcess[str]:
        return self.run("exec", "-T", service, *command, timeout=timeout)

    def popen(self, service: str, *command: str) -> Popen[str]:
        return subprocess.Popen(
            self.command("exec", "-T", service, *command),
            stdout=PIPE,
            stderr=PIPE,
            text=True,
        )

    def down(self) -> CompletedProcess[str]:
        return self.run(
            "down",
            "-v",
            "--remove-orphans",
            timeout=60,
            check=False,
        )

    def resource_ids(self, kind: str) -> list[str]:
        commands = {
            "container": ["docker", "ps", "-aq"],
            "volume": ["docker", "volume", "ls", "-q"],
            "network": ["docker", "network", "ls", "-q"],
        }
        if kind not in commands:
            raise ValueError(f"unsupported Docker resource kind: {kind}")
        result = subprocess.run(
            [
                *commands[kind],
                "--filter",
                f"label=com.docker.compose.project={self.project_name}",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        return [line for line in result.stdout.splitlines() if line.strip()]
