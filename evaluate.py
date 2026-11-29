"""Evaluation entry point on the host. See evals/run.py and docs/EVALUATION.md."""
import subprocess
import sys

if sys.argv[1:2] == ["tables"]:
    raise SystemExit(subprocess.run([sys.executable, "-m", "evals.score"]).returncode)
raise SystemExit(subprocess.run(["docker", "compose", "run", "--rm", "--no-deps", "-T", "-v", "./results:/app/results",
                                 "lab", "python", "-m", "evals.run", *sys.argv[1:]]).returncode)
