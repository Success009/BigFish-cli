# run_tests.py - Test Runner for Big Fish CLI
import os
import sys
import subprocess
import unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # tools/ -> project root
sys.path.insert(0, ROOT)
import paths  # noqa
from rich.console import Console
from rich.panel import Panel

# Auto-use project virtualenv if running from system python
venv_python = os.path.join(ROOT, "venv", "bin", "python")
if os.path.exists(venv_python) and os.path.abspath(sys.executable) != os.path.abspath(venv_python):
    result = subprocess.run([venv_python] + sys.argv, cwd=ROOT)
    sys.exit(result.returncode)

console = Console()

def run_suite():
    console.print(Panel("[bold cyan]Running Big Fish CLI Modular Test Suite...[/bold cyan]", border_style="cyan"))
    loader = unittest.TestLoader()
    start_dir = os.path.join(ROOT, "tools", "tests")
    suite = loader.discover(start_dir, pattern="test_*.py", top_level_dir=os.path.join(ROOT, "tools"))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    if result.wasSuccessful():
        console.print(Panel(f"[bold green]✔ ALL {result.testsRun} TESTS PASSED SUCCESSFULLY![/bold green]", border_style="green"))
        sys.exit(0)
    else:
        console.print(Panel(f"[bold red]❌ TEST SUITE FAILED: {len(result.failures)} Failures, {len(result.errors)} Errors[/bold red]", border_style="red"))
        sys.exit(1)

if __name__ == "__main__":
    run_suite()
