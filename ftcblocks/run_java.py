"""Compiles a program and runs it. Runs in the Program terminal: run_java.py <folder of javac> <folder of the source> <folder for the classes> <file> <class> [libraries]

Only the file and what it uses are compiled, so a mistake in another program does not matter.
"""

import os
import shutil
import subprocess
import sys


def main(java, source, out, file, name, *libraries):
    exe = ".exe" if os.name == "nt" else ""
    print(f"\x1b[90mCompiling {os.path.basename(file)}…\x1b[0m", flush=True)
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out, exist_ok=True)
    path = os.pathsep.join([out, *libraries])
    try:
        if subprocess.run([os.path.join(java, "javac" + exe), "-encoding", "UTF-8", "-cp", path, "-sourcepath", source, "-d", out, file]).returncode:
            print("\n\x1b[31mThe program was not started, because it does not compile. The lines above say where.\x1b[0m", flush=True)
            return 1
        print(f"\x1b[90mRunning {name}\x1b[0m\n", flush=True)
        code = subprocess.run([os.path.join(java, "java" + exe), "-cp", path, name]).returncode
    except KeyboardInterrupt:
        return 130
    if code:
        print(f"\n\x1b[31mThe program stopped with code {code}.\x1b[0m", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
