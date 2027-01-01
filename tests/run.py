"""Tests the exporter's file reader, the welcome message's text, and how the fixes tell compressed data. Usage: python tests/run.py
(after fetch_deps.py; needs a JDK: JAVA_HOME or javac in the PATH)"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

here = Path(__file__).resolve().parent
java = Path(os.environ['JAVA_HOME']) / 'bin' if 'JAVA_HOME' in os.environ else Path()
android = here.parent / 'deps/platform/android.jar'
with tempfile.TemporaryDirectory() as out:
    subprocess.run([java / 'javac', '-encoding', 'UTF-8', '-d', out, '-cp', android, *here.parent.glob('export/moyai/*.java'), *here.glob('*.java')], check=True)
    for test in 'WorldFileTest', 'ScreenTest':
        subprocess.run([java / 'java', '-cp', f'{out}{os.pathsep}{android}', f'moyai.{test}'], check=True)
subprocess.run([sys.executable, here / 'compressed_test.py'], check=True)
