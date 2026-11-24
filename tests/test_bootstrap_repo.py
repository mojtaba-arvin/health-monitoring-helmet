from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "bootstrap_repo.py"
EXPECTED_LABELS = [
    "area:core", "area:hal", "area:proto", "area:firmware", "area:sim",
    "area:eval", "area:gateway", "area:dashboard", "area:hil", "area:docs",
    "area:tools", "area:evidence", "area:security", "tier:T0", "tier:T1",
    "tier:T2", "tier:T3", "tier:T4", "evidence", "human-gate",
    "human-approved", "agent-independent-review", "ci-slot-1", "ci-slot-2",
    "t0-passed", "guard-violation", "ci-allow", "run-sim",
]
EXPECTED_MILESTONES = ["M0", "M1", "M2", "M3", "M4", "M5"]
EXPECTED_SETTINGS = {
    "allow_squash_merge": True,
    "allow_merge_commit": False,
    "allow_rebase_merge": False,
    "allow_auto_merge": False,
    "delete_branch_on_merge": True,
    "has_wiki": False,
    "has_projects": False,
}


class BootstrapRepoTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.bin_dir = self.root / "bin"
        self.bin_dir.mkdir()
        self.state_path = self.root / "state.json"
        self.log_path = self.root / "mutations.jsonl"
        self.state_path.write_text(json.dumps({
            "labels": ["area:core"],
            "milestones": ["M0"],
            "settings": {
                "allow_squash_merge": False,
                "allow_merge_commit": True,
                "allow_rebase_merge": True,
                "allow_auto_merge": True,
                "delete_branch_on_merge": False,
                "has_wiki": True,
                "has_projects": True,
            },
            "mutations": [],
        }), encoding="utf-8")
        fake_gh = self.bin_dir / "gh"
        fake_gh.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            "state_path=os.environ['FAKE_GH_STATE']\n"
            "log_path=os.environ['FAKE_GH_LOG']\n"
            "state=json.load(open(state_path, encoding='utf-8'))\n"
            "args=sys.argv[1:]\n"
            "if args[:2] == ['auth', 'status']:\n"
            "    raise SystemExit(0)\n"
            "if not args or args[0] != 'api':\n"
            "    raise SystemExit(2)\n"
            "endpoint=next((x for x in args if x.startswith('repos/')), '')\n"
            "method=args[args.index('--method')+1] if '--method' in args else 'GET'\n"
            "fields={}\n"
            "for flag in ('-f','-F'):\n"
            "    for i,x in enumerate(args[:-1]):\n"
            "        if x == flag:\n"
            "            k,v=args[i+1].split('=',1)\n"
            "            fields[k]=v\n"
            "if method == 'GET' and '/labels?' in endpoint:\n"
            "    print('\\n'.join(state['labels']))\n"
            "elif method == 'GET' and '/milestones?state=all&per_page=' in endpoint:\n"
            "    print('\\n'.join(state['milestones']))\n"
            "elif method == 'GET' and endpoint.count('/') == 2:\n"
            "    print(json.dumps(state['settings']))\n"
            "elif method == 'POST' and endpoint.endswith('/labels'):\n"
            "    state['labels'].append(fields['name'])\n"
            "    state['mutations'].append({'method':method,'endpoint':endpoint,'fields':fields})\n"
            "    json.dump(state, open(state_path,'w',encoding='utf-8'))\n"
            "    print('{}')\n"
            "elif method == 'POST' and endpoint.endswith('/milestones'):\n"
            "    state['milestones'].append(fields['title'])\n"
            "    state['mutations'].append({'method':method,'endpoint':endpoint,'fields':fields})\n"
            "    json.dump(state, open(state_path,'w',encoding='utf-8'))\n"
            "    print('{}')\n"
            "elif method == 'PATCH' and endpoint.count('/') == 2:\n"
            "    for k,v in fields.items(): state['settings'][k]=(v == 'true')\n"
            "    state['mutations'].append({'method':method,'endpoint':endpoint,'fields':fields})\n"
            "    json.dump(state, open(state_path,'w',encoding='utf-8'))\n"
            "    print(json.dumps(state['settings']))\n"
            "else:\n"
            "    raise SystemExit('unexpected fake gh request: '+repr(args))\n",
            encoding="utf-8",
        )
        fake_gh.chmod(0o755)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def run_bootstrap(self, *args: str) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env.update({
            "PATH": f"{self.bin_dir}{os.pathsep}{env.get('PATH', '')}",
            "FAKE_GH_STATE": str(self.state_path),
            "FAKE_GH_LOG": str(self.log_path),
        })
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--repo", "owner/helmet", *args],
            check=False,
            capture_output=True,
            text=True,
            env=env,
        )

    def state(self) -> dict[str, object]:
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def test_default_mode_is_dry_run_and_performs_no_mutation(self) -> None:
        result = self.run_bootstrap()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("DRY RUN complete", result.stdout)
        self.assertIn("would create label area:hal", result.stdout)
        self.assertIn("would create milestone M1", result.stdout)
        self.assertEqual(self.state()["mutations"], [])

    def test_apply_creates_missing_resources_and_converges_settings(self) -> None:
        result = self.run_bootstrap("--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        state = self.state()
        self.assertCountEqual(state["labels"], EXPECTED_LABELS)
        self.assertCountEqual(state["milestones"], EXPECTED_MILESTONES)
        self.assertEqual(state["settings"], EXPECTED_SETTINGS)
        self.assertIn("bootstrap applied and verified", result.stdout)
        self.assertGreater(len(state["mutations"]), 0)

    def test_apply_is_idempotent_after_first_success(self) -> None:
        first = self.run_bootstrap("--apply")
        self.assertEqual(first.returncode, 0, first.stderr)
        mutations_after_first = len(self.state()["mutations"])
        second = self.run_bootstrap("--apply")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(len(self.state()["mutations"]), mutations_after_first)
        self.assertIn("already match", second.stdout)

    def test_rejects_invalid_repository_name_before_calling_gh(self) -> None:
        env = os.environ.copy()
        env["PATH"] = f"{self.bin_dir}{os.pathsep}{env.get('PATH', '')}"
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--repo", "not-a-repository", "--apply"],
            check=False, capture_output=True, text=True, env=env,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("owner/name", result.stderr)


if __name__ == "__main__":
    unittest.main()
