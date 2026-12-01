"""Dev environment admission: no legacy pytest timing or HTML reporting plugins."""
from importlib.metadata import distributions
import re

def normalized(name):
    return re.sub(r"[-_.]+", "-", name).lower()

def main():
    installed = {normalized(d.metadata["Name"]) for d in distributions()}
    retired = {"pytest-benchmark", "pytest-html"}
    required = {"pytest", "pytest-codspeed", "pytest-xdist", "pytest-cov"}
    if installed & retired:
        raise SystemExit(f"Retired pytest plugins installed: {sorted(installed & retired)}")
    if required - installed:
        raise SystemExit(f"Required pytest plugins missing: {sorted(required - installed)}")
    print("PYTEST_PLUGIN_ADMISSION_PASS", sorted(required))

if __name__ == "__main__":
    main()
