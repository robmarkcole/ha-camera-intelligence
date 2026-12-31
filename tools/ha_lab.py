"""Run disposable Core and supervise a session-scoped worker. No listeners."""

import argparse
import base64
from contextlib import ExitStack
import getpass
import json
import struct
import subprocess
import sys
import time

from dev import scene_wire, worker
from tools import dev_ha, package_component, pi_bench


REPLY_SIZE = worker.NANO_REPLY.size + scene_wire.SIZE


def core_command(
    socket,
    scripted,
    disconnect,
    seconds,
    *,
    scenes=False,
    visits=False,
    visit_hz=2,
    held_out=False,
    adaptive=False,
    model="nano",
):
    source = "import pathlib, sys\nsys.path[:0] = ['/tmp','/config']\n"
    files = {
        "/tmp/" + name: pi_bench.DEV / name
        for name in ("smoke.py", "worker.py", "benchmark.py", "scene_wire.py")
    }
    if adaptive and held_out != "v3":
        raise ValueError("Adaptive sampling requires the confidence replay")
    if visit_hz not in (1, 2) or (not visits and visit_hz != 2):
        raise ValueError("Invalid visit rate")
    if held_out:
        if not visits or visit_hz != 2:
            raise ValueError("Held-out replay requires 2 Hz visits")
        if held_out not in (True, "v1", "v2", "v3"):
            raise ValueError("Unknown visit suite")
        if held_out in ("v2", "v3"):
            files["/tmp/spatial_suite.py"] = pi_bench.DEV / "spatial_suite.py"
        else:
            files["/tmp/held_out.py"] = pi_bench.DEV / "held_out.py"
    if visits:
        if not scenes:
            raise ValueError("Visit replay requires scene mode")
        files["/tmp/visits.py"] = pi_bench.DEV / "visits.py"
    if scenes:
        if scripted or disconnect or seconds:
            raise ValueError("Use a real worker and the fixed evaluation schedule")
        for name in ("scenes.py", "metrics.py"):
            files["/tmp/" + name] = pi_bench.DEV / name
    package = base64.b64encode(package_component.archive()).decode()
    source += "import base64, io, zipfile\n"
    source += f"with zipfile.ZipFile(io.BytesIO(base64.b64decode({package!r}))) as z: z.extractall('/config')\n"
    if scripted:
        metadata = (pi_bench.DEV.parent / "hacs.json").read_text()
        source += f"MARKETPLACE = {metadata!r}\n"
    source += f"MODEL = {model!r}\n"
    # Keep each argument below the Linux per-string limit as allowlists grow.
    wire = files.pop("/tmp/scene_wire.py").read_text()
    source += "pathlib.Path('/tmp/scene_wire.py').write_text(sys.argv.pop())\n"
    for location, path in files.items():
        source += f"p = pathlib.Path({location!r})\np.parent.mkdir(parents=True, exist_ok=True)\np.write_text({path.read_text()!r})\n"
    source += f"SCRIPTED, DISCONNECT, SECONDS, VISITS = {scripted!r}, {disconnect!r}, {seconds!r}, {visits!r}\n"
    source += (
        f"VISIT_HZ, HELD_OUT, ADAPTIVE = {visit_hz!r}, {held_out!r}, {adaptive!r}\n"
    )
    return [
        *dev_ha.command(socket)[:-1],
        "-c",
        source
        + (
            pi_bench.DEV / ("scene_eval.py" if scenes else "integration.py")
        ).read_text(),
        wire,
    ]


class Relay:
    """Bridge one stream to a verified Pi process, resetting only its sequence on restart."""

    def __init__(
        self,
        target,
        disconnect,
        *,
        scenes=False,
        visits=False,
        held_out=False,
        regions=False,
        mode="int8",
    ):
        self.mode = mode
        self.scenes = scenes
        self.visits = visits
        self.held_out = held_out
        self.regions = regions
        self.target = target
        self.disconnect = disconnect
        self.stack = ExitStack()
        self.payload = pi_bench.worker_payload(self.mode) if target else None
        self.peer = None
        self.starts = 0

    def switch(self, choice):
        if choice not in (1, 2) or self.scenes or self.regions or not self.target:
            raise ValueError("Invalid worker selection")
        mode = ("int8", "small")[choice - 1]
        payload = pi_bench.worker_payload(mode)
        self.stack.close()
        self.peer = None
        self.mode, self.payload = mode, payload
        self.start()

    def start(self):
        self.peer, _, _ = pi_bench.connect(
            self.stack,
            self.target,
            self.mode,
            self.payload,
            scenes=self.scenes,
            multi=True,
            visits=self.visits,
            held_out=self.held_out,
            regions=self.regions,
        )
        self.starts += 1
        self.number = 0

    def exchange(self, sequence, frame):
        if self.scenes:
            if self.held_out == "v3":
                fixture = scene_wire.identify_confidence(frame)
            elif self.held_out == "v2":
                fixture = scene_wire.identify_spatial(frame)
            elif self.held_out:
                fixture = scene_wire.identify_held_out(frame)
            elif self.visits:
                fixture = scene_wire.identify_visit(frame)
            else:
                fixture = scene_wire.identify(frame)
            if not self.target or self.peer is None:
                raise ValueError("Paired worker required")
            pi_bench.upload(
                self.peer.stdin, worker.REQUEST.pack(sequence, len(frame)) + frame, 2
            )
            reply = pi_bench.read_exact(self.peer.stdout, REPLY_SIZE, 2)
            worker.object_response(
                reply,
                sequence,
                fixture,
                scene_wire,
                scenes=True,
                held_out=self.held_out,
            )
            return reply
        fixture = worker.identify(frame)
        if fixture not in (2, 3):
            raise ValueError("720p fixtures only")
        if not self.target:
            # Deterministic scripted regression only. No model metrics are inferred.
            if self.disconnect and sequence == 8:
                return bytes(REPLY_SIZE)
            cycle = ((0, 0, 1), (1, 0), (1,), (1,), (0, 1), (), (), ())
            kinds = cycle[(sequence - 1) % len(cycle)]
            label = kinds[0] if kinds else 2
            boxes = [
                (kind, 0.9 - 0.1 * i, (0.3 * i, 0.1, 0.3 * i + 0.2, 0.8))
                for i, kind in enumerate(kinds)
            ]
            time.sleep(0.31)
            return worker.NANO_REPLY.pack(
                sequence,
                fixture,
                label,
                10,
                1,
                1,
                1,
                1,
                1,
                1,
                1,
                0.1 if label == 2 else 0.9,
            ) + scene_wire.pack(boxes)
        try:
            if self.peer is None:
                self.start()
                # Startup can outlive the sample deadline. Wait for a fresh frame.
                return bytes(REPLY_SIZE)
            if self.disconnect and sequence == 8:
                self.peer.kill()
                self.peer.wait(timeout=3)
            self.number += 1
            pi_bench.upload(
                self.peer.stdin, worker.request(self.number, frame, fixture), 2
            )
            reply = pi_bench.read_exact(self.peer.stdout, REPLY_SIZE, 2)
            worker.object_response(reply, self.number, fixture, scene_wire)
            return struct.pack("!I", sequence) + reply[4:]
        except (OSError, EOFError, ValueError, struct.error):
            self.stack.close()
            self.peer = None
            # A reserved invalid reply faults the active request. Never report absence.
            return bytes(REPLY_SIZE)


def run(
    target=None,
    disconnect=False,
    seconds=0,
    *,
    scenes=False,
    visits=False,
    visit_hz=2,
    held_out=False,
    adaptive=False,
    regions=False,
    model="nano",
):
    if model == "both" and (scenes or disconnect):
        raise ValueError("Use model switching only in the native setup lab")
    if model not in ("nano", "small", "both") or (
        model != "nano" and (not target or regions)
    ):
        raise ValueError("Small requires the full-frame Pi lab")
    if regions and (not target or adaptive or (scenes and held_out != "v3")):
        raise ValueError("Regions require the native Pi lab or fixed v3 replay")
    command = core_command(
        pi_bench.local_socket(),
        target is None,
        disconnect,
        seconds,
        scenes=scenes,
        visits=visits,
        visit_hz=visit_hz,
        held_out=held_out,
        adaptive=adaptive,
        model=model,
    )
    relay = Relay(
        target,
        disconnect,
        scenes=scenes,
        visits=visits,
        held_out=held_out,
        regions=regions,
        mode="small" if model == "small" else "int8",
    )
    with relay.stack, ExitStack() as stack:
        if target:
            relay.start()
        core = stack.enter_context(
            subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=0,
            )
        )
        stack.callback(core.kill)
        expected = 1
        deadline = time.monotonic() + (390 if held_out else 120) + seconds
        while time.monotonic() < deadline:
            try:
                header = pi_bench.read_exact(core.stdout, worker.REQUEST.size, 30)
            except EOFError:
                break
            sequence, length = worker.REQUEST.unpack(header)
            if sequence == 0 and model == "both":
                relay.switch(length)
                pi_bench.upload(core.stdin, worker.READY, 3)
                continue
            if sequence != expected or not 0 < length <= worker.MAX_BYTES:
                raise ValueError("Invalid lab frame")
            expected += 1
            frame = pi_bench.read_exact(core.stdout, length, 2)
            pi_bench.upload(core.stdin, relay.exchange(sequence, frame), 3)
        if core.wait(timeout=10):
            raise RuntimeError("Core scenario failed")
        lines = [
            s[4:] for s in core.stderr.read().splitlines() if s.startswith(b"LAB ")
        ]
        if len(lines) != 1:
            raise RuntimeError("Missing report")
        report = json.loads(lines[0])
        if model == "both":
            if relay.mode != "small" or relay.starts != 2:
                raise RuntimeError("Incomplete model switch")
            report["mode"] = "nano_to_small"
        elif target:
            report["mode"] = "small_448_int8" if model == "small" else "nano_int8"
        if regions and held_out == "v3":
            if expected - 1 != report["frames"] + 2:
                raise ValueError("Incomplete region replay")
            report["regions"] = pi_bench.region_summary(relay.peer, expected - 1)
        return {**report, "worker_starts": relay.starts}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--pi", action="store_true")
    modes.add_argument("--scripted", action="store_true")
    parser.add_argument(
        "--disconnect",
        action="store_true",
        help="Fault the eighth request and verify recovery",
    )
    parser.add_argument(
        "--seconds",
        type=int,
        default=0,
        help="Additional steady sampling after the scenario",
    )
    parser.add_argument(
        "--adaptive",
        action="store_true",
        help="Use 3 Hz bursts on uncertainty during the v3 replay",
    )
    parser.add_argument(
        "--regions",
        action="store_true",
        help="Recheck small people on the Pi in the native lab or fixed 2 Hz v3 replay",
    )
    replay = parser.add_mutually_exclusive_group()
    replay.add_argument(
        "--held-out",
        nargs="?",
        const="v1",
        choices=("v1", "v2", "v3"),
        help="Frozen 2 Hz replay (default v1, v2 spatial, v3 confidence)",
    )
    replay.add_argument(
        "--visits",
        nargs="?",
        type=int,
        choices=(1, 2),
        const=2,
        help="Time annotated zone visits at 1 or 2 Hz (default 2)",
    )
    replay.add_argument(
        "--scenes",
        action="store_true",
        help="Measure annotated scene accuracy on the Pi",
    )
    parser.add_argument("--model", choices=("nano", "small", "both"), default="nano")
    args = parser.parse_args()
    if args.model != "nano" and (not args.pi or args.regions):
        sys.exit("Use Small with --pi and without --regions")
    if args.model == "both" and (
        args.scenes or args.visits or args.held_out or args.disconnect
    ):
        sys.exit("Use --model both with the native setup lab only")
    if args.regions and (
        not args.pi
        or args.adaptive
        or args.scenes
        or args.visits
        or args.held_out not in (None, "v3")
    ):
        sys.exit("Use --regions with --pi alone or with fixed --held-out v3")
    if args.adaptive and args.held_out != "v3":
        sys.exit("Use --adaptive with --pi --held-out v3")
    if (args.scenes or args.visits or args.held_out) and (
        not args.pi or args.disconnect or args.seconds
    ):
        sys.exit("Use --pi with one replay mode and no other options")
    if not 0 <= args.seconds <= 3600:
        sys.exit("Select 0 to 3600 seconds")
    target = None
    if args.pi:
        target = (
            getpass.getpass("Verified Pi SSH destination (hidden) ")
            if sys.stdin.isatty()
            else sys.stdin.readline(256)
        ).strip()
        if not target:
            sys.exit("Missing Pi destination")
    try:
        print(
            json.dumps(
                run(
                    target,
                    args.disconnect,
                    args.seconds,
                    scenes=args.scenes or bool(args.visits) or bool(args.held_out),
                    visits=bool(args.visits) or bool(args.held_out),
                    held_out=args.held_out or False,
                    visit_hz=args.visits or 2,
                    adaptive=args.adaptive,
                    regions=args.regions,
                    model=args.model,
                ),
                indent=2,
            )
        )
    except (OSError, EOFError, RuntimeError, ValueError, subprocess.SubprocessError):
        sys.exit(
            "Lab failed. Check the pinned environment, SSH pairing and scenario privately."
        )
