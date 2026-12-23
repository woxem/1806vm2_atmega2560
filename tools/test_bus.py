import shutil
import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def main():
    if shutil.which('g++') is None:
        print('bus host tests: SKIP (g++ not found)')
        return
    with tempfile.TemporaryDirectory() as tmp:
        executable = Path(tmp) / 'bus_host_test'
        subprocess.run([
            'g++', '-std=c++11', '-I', str(ROOT / 'tools' / 'host'),
            str(ROOT / 'tools' / 'bus_host_test.cpp'), '-o', str(executable),
        ], check=True)
        subprocess.run([str(executable)], check=True)


if __name__ == '__main__':
    main()
