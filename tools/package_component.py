"""Build the same development archive used by the offline HA lab."""

import io
import sys
from pathlib import Path
from zipfile import ZipFile, ZipInfo

from tools import privacy

PREFIX = "custom_components/camera_intelligence/"


def archive():
    stream = io.BytesIO()
    with ZipFile(stream, "w") as package:
        for raw in privacy.git("ls-files", "-z", "--", PREFIX).split(b"\0"):
            if not raw:
                continue
            name = raw.decode()
            source = privacy.check_path(raw)
            path = privacy.ROOT / name
            if path.resolve() != path or not path.is_file():
                raise ValueError("Invalid component path")
            data = path.read_bytes()
            privacy.scan(data, source)
            package.writestr(ZipInfo(name), data)
    return stream.getvalue()


def export(path):
    if path.suffix != ".zip" or path.resolve().is_relative_to(privacy.ROOT):
        raise ValueError("Choose a new zip outside this checkout")
    data = archive()
    with path.open("xb") as output:
        output.write(data)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Provide a new development archive path")
    export(Path(sys.argv[1]))
