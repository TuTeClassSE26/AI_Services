"""Run only the generated slice template inside the isolated renderer container."""

import pathlib
import shutil
import subprocess
import tempfile

with tempfile.TemporaryDirectory(dir="/tmp") as folder:
    path = pathlib.Path(folder)
    shutil.copyfile("/work/source.tex", path / "source.tex")
    subprocess.run(
        [
            "latex",
            "-no-shell-escape",
            "-halt-on-error",
            "-interaction=batchmode",
            "source.tex",
        ],
        cwd=path,
        check=True,
        timeout=20,
        stdout=subprocess.DEVNULL,
    )
    subprocess.run(
        ["dvisvgm", "--no-fonts", "--bbox=min", "--output=output.svg", "source.dvi"],
        cwd=path,
        check=True,
        timeout=15,
        stdout=subprocess.DEVNULL,
    )
    output = (path / "output.svg").read_bytes()
    if not output or len(output) > 5 * 1024 * 1024:
        raise ValueError("SVG size outside limits")
    pathlib.Path("/work/output.svg").write_bytes(output)
