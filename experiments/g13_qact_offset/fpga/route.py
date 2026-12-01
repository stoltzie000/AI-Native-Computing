"""Place, route and check the full-rate or PLL-divided board self-test with openXC7."""
import argparse
import json
from pathlib import Path
import subprocess

from assemble_image import assemble


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="directory containing frames.hex and results.hex")
    parser.add_argument("--profile", choices=("full","bringup"), default="full")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--product-pipe", action="store_true",
                        help="route the registered QACT multiplier-to-Q8 candidate")
    parser.add_argument("--bitstream", action="store_true", help="assemble and decode the bring-up image after a passing route")
    args = parser.parse_args()
    if args.bitstream and args.profile != "bringup":
        parser.error("--bitstream requires the bringup profile")
    build = args.output.resolve()
    fpga = Path(__file__).resolve().parent
    root = fpga.parents[2]
    if not all((build / f).is_file() for f in ("frames.hex","results.hex")):
        parser.error("run validate.py first or provide its two board-test ROMs")
    sources = [root / f for f in (fpga / "pipeline.f").read_text().splitlines()]
    sources.append(fpga / "arty_bram_selftest.v")
    top, target = "arty_bram_selftest", 100.0
    if args.profile == "bringup":
        top, target = "arty_bram_bringup", 6.25
        sources.append(fpga / f"{top}.v")
    commands = "read_verilog -sv -DSYNTHESIS " + " ".join(f'"{p}"' for p in sources)
    if args.product_pipe:
        commands += f"; chparam -set PRODUCT_PIPE 1 {top}"
    commands += f"; synth_xilinx -family xc7 -flatten -top {top}; check -assert; write_json board.json; stat"
    with (build / "board-yosys.log").open("w") as log:
        subprocess.run(["yosys","-Q","-T","-p",commands], cwd=build, stdout=log,
                       stderr=subprocess.STDOUT, check=True)
    report = build / "board-route.json"
    report.unlink(missing_ok=True)  # a failed retry must never inherit a prior timing report
    fasm_args = ["-o","fasm=board.fasm"] if args.bitstream else []
    with (build / "board-route.log").open("w") as log:
        subprocess.run(["nextpnr-xilinx","--device","xc7a100tcsg324-1","--json","board.json",
                        "-o",f"xdc={fpga / 'arty_a7_100t.xdc'}","--freq","100","--seed",str(args.seed),
                        "--timing-allow-fail","--detailed-timing-report","--report",report.name,*fasm_args],
                       cwd=build, stdout=log, stderr=subprocess.STDOUT, check=True)
    clocks = json.loads(report.read_text())["fmax"]
    if len(clocks) != 1:
        raise RuntimeError(f"expected one timed core clock: {clocks}")
    clock, timing = next(iter(clocks.items()))
    if abs(timing["constraint"] - target) > 0.001 or timing["achieved"] <= 0:
        raise RuntimeError(f"invalid clock constraint or timing result: {clocks}")
    print(f"ROUTED xc7a100tcsg324-1 seed={args.seed} product_pipe={int(args.product_pipe)} clock={clock} target_mhz={target} estimated_mhz={timing['achieved']:.3f}", flush=True)
    if timing["achieved"] < target:
        raise SystemExit(f"NOT_MET: {target} MHz routed setup estimate")
    if args.bitstream:
        assemble(build)


if __name__ == "__main__":
    main()
