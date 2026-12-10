#!/usr/bin/env python3
"""Run only preregistered experiments with a signed protocol tag and clean source tree."""
from __future__ import annotations
import argparse, hashlib, json, os, re, subprocess, sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
ID_RE=re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")

class ExperimentError(RuntimeError): pass

def run(args,check=True):
    result=subprocess.run(args,cwd=ROOT,text=True,capture_output=True,check=False)
    if check and result.returncode:
        raise ExperimentError(result.stderr.strip() or result.stdout.strip() or "command failed")
    return result

def protocol_tag(experiment_id):
    if not ID_RE.fullmatch(experiment_id):
        raise ExperimentError("invalid experiment ID")
    return f"protocol/{experiment_id}-v1"

def verify_timestamp(experiment_id):
    proof=ROOT/"evidence"/"protocols"/f"{experiment_id}.ots"
    if not proof.is_file():
        raise ExperimentError(f"OpenTimestamps proof is missing: {proof.relative_to(ROOT)}")
    verified=run(["ots","verify",str(proof)],check=False)
    if verified.returncode:
        raise ExperimentError(f"OpenTimestamps proof verification failed: {proof.relative_to(ROOT)}")
    return proof


def verify_protocol(experiment_id):
    protocol=ROOT/"evidence"/"protocols"/f"{experiment_id}.md"
    if not protocol.is_file():
        raise ExperimentError(f"protocol file is missing: {protocol.relative_to(ROOT)}")
    registry=ROOT/"eval"/"experiments"/"registry.json"
    if registry.is_file():
        data=json.loads(registry.read_text(encoding="utf-8"))
        experiment=data.get("experiments",{}).get(experiment_id)
        if isinstance(experiment,dict) and experiment.get("validation_level")=="implementation-verification":
            if experiment.get("command") != ["just","check"]:
                raise ExperimentError("implementation verification accepts only the exact ['just', 'check'] command")
            digest=hashlib.sha256(protocol.read_bytes()).hexdigest()
            return f"sha256:{digest}"
    tag=protocol_tag(experiment_id)
    run(["git","fetch","origin",f"+refs/tags/{tag}:refs/tags/{tag}"])
    verified=run(["git","tag","-v",tag],check=False)
    if verified.returncode:
        raise ExperimentError(f"protocol tag is missing or unsigned: {tag}")
    verify_timestamp(experiment_id)
    return tag

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment_id")
    parser.add_argument("--verify-only", action="store_true")
    args=parser.parse_args()
    try:
        tag=verify_protocol(args.experiment_id)
        if args.verify_only:
            print(f"protocol verified: {tag}")
            return 0
        if tag.startswith("sha256:"):
            raise ExperimentError("M1 implementation verification runs only through the dedicated m1-evaluation workflow")
        if os.environ.get("HELMET_EVIDENCE_WORKFLOW") != "1":
            raise ExperimentError("T4 experiments may run only through the evidence workflow")
        status=run(["git","status","--porcelain"]).stdout
        if status.strip():
            raise ExperimentError("experiment runs require a clean working tree")
        registry=ROOT/"eval"/"experiments"/"registry.json"
        if not registry.is_file():
            raise ExperimentError("no experiment registry exists; no experiment may run")
        data=json.loads(registry.read_text(encoding="utf-8"))
        experiment=data.get("experiments",{}).get(args.experiment_id)
        if not isinstance(experiment,dict):
            raise ExperimentError(f"experiment is not registered: {args.experiment_id}")
        command=experiment.get("command")
        if not isinstance(command,list) or not command or any(not isinstance(x,str) for x in command):
            raise ExperimentError("registered experiment must define a non-empty argv list")
        print(f"protocol={tag}")
        print(f"experiment={args.experiment_id}")
        run(command)
        print("experiment command completed; evidence manifest verification remains mandatory")
        return 0
    except (OSError,json.JSONDecodeError,ExperimentError) as exc:
        print(f"experiment: {exc}",file=sys.stderr)
        return 2

if __name__=="__main__":
    raise SystemExit(main())
