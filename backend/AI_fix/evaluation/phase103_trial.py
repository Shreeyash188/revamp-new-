"""Run the same six synthetic controls for current and candidate providers."""
import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from . import priority_trial as trial


def run(name):
    trial.MODELS = {
        "Kitani": ["qwen/qwen4-35b-a3b"],
        "Apinex": ["free/deepseek-v4.1-flash"],
        "FreeModel": ["gpt-6-luna", "glm-5.3-flash"],
    }
    return trial.worker(name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", required=True)
    parser.parse_args()
    with ProcessPoolExecutor(max_workers=3) as pool:
        rows = [record for group in pool.map(run, ("Kitani","Apinex","FreeModel")) for record in group]
    Path(__file__).with_name("phase103-results.json").write_text(json.dumps(rows, indent=2), encoding="utf8")
