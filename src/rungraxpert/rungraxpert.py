"""
rungraxpert: Command-line wrapper for GraXpert via Siril.
"""

import argparse
import datetime
import os
import platform
import shutil
import subprocess
import sys
from itertools import count
from pathlib import Path
from typing import NoReturn

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
"""Path to directory containing this Python script."""
sys.path.append(str(SCRIPT_DIR))
"""Allow rungraxpert CLI to import modules from script directory."""

# pylint: disable=wrong-import-position
from __init__ import __version__  # pylint: disable=no-name-in-module

# pylint: enable=wrong-import-position


# Global Constants

SCRIPT_NAME: str = os.path.basename(__file__).split(".")[0]
"""Name of this script without .py extension."""
SIRIL: Path
"""Path to the Siril executable."""


# Global Variables

ARGS: argparse.Namespace
"""Parsed command-line arguments."""


def print_msg(msg: str) -> None:
    """Print a message unless quiet mode is enabled."""
    if not ARGS.quiet:
        print(msg)


def cleanup_and_exit(status: int = 0) -> NoReturn:
    """Clean up and exit with the given status code."""
    print_msg(f"{SCRIPT_NAME} finished.")
    if ARGS.interactive:
        input("Press Enter to exit ...")

    sys.exit(status)


def fatal_error(msg: str) -> NoReturn:
    """Print a CRITICAL message and sys.exit(1)."""
    print(f"CRITICAL - {msg}; exiting.", file=sys.stderr)
    cleanup_and_exit(1)


def set_siril_path() -> Path:
    """Locate the Siril executable."""

    if os.environ.get("SIRIL_PATH"):
        candidate = Path(os.environ["SIRIL_PATH"])
        if candidate.is_file():
            return candidate

        fatal_error(f"SIRIL_PATH does not point to a valid executable:\n  {candidate}")

    system = platform.system()

    candidates: list[Path] = []

    if system == "Windows":
        candidates = [
            Path(r"C:\Program Files\Siril\bin\siril-cli.exe"),
            Path(r"C:\Program Files\Siril\bin\siril.exe"),
            Path(r"C:\Program Files\Siril\siril-cli.exe"),
            Path(r"C:\Program Files\Siril\siril.exe"),
            Path(os.environ.get("LOCALAPPDATA", ""))
            / "Programs"
            / "Siril"
            / "bin"
            / "siril-cli.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Siril" / "bin" / "siril.exe",
        ]

    elif system == "Darwin":
        candidates = [
            Path("/Applications/Siril.app/Contents/MacOS/siril"),
            Path("/Applications/Siril.app/Contents/MacOS/siril-cli"),
        ]

    else:
        candidates = [
            Path("/usr/bin/siril-cli"),
            Path("/usr/local/bin/siril-cli"),
            Path("/usr/bin/siril"),
            Path("/usr/local/bin/siril"),
        ]

    for candidate in candidates:
        if candidate.is_file():
            return candidate

    executable = shutil.which("siril-cli")
    if executable:
        return Path(executable)

    executable = shutil.which("siril")
    if executable:
        return Path(executable)

    fatal_error(
        "Could not locate Siril.\nSet the SIRIL_PATH environment variable to the Siril executable."
    )


def output_files(infile: Path, *outfiles: Path) -> list[Path]:
    """Return output filename list based on the input file name.

    Args:
        infile (Path): Input file path.
        *outfiles (Path): Output file paths.

    Returns:
        list[Path]: List of output file paths with _n suffixes added if
        necessary to prevent overwriting.
    """

    out_files: list[Path] = list(outfiles)
    """Updated list of output file paths."""

    # Handle existing output file

    for f in out_files:
        if f.exists():
            if ARGS.interactive:
                print(f"Output file already exists:{f}", file=sys.stderr)
            break
    else:
        return out_files  # No output files already exist

    # At least one output file exists
    while True:
        choice = (
            input("Choose: (O)verwrite, (N)ew unique file, (A)bort: ").strip().upper()
            if ARGS.interactive
            else "N"
        )

        if choice == "O":
            break

        elif choice == "N":
            for i in count(1):
                for f in out_files:
                    base, ext = os.path.splitext(f)
                    candidate = f"{base}_{i}{ext}"
                    if os.path.exists(candidate):
                        break
                else:
                    out_files = [
                        Path(f"{os.path.splitext(f)[0]}_{i}{os.path.splitext(f)[1]}")
                        for f in out_files
                    ]
                    return out_files

        elif choice == "A":
            cleanup_and_exit(1)

        else:
            print("Invalid choice. Please enter O, N, or A.", file=sys.stderr)

    return out_files


def prompt_for_options() -> None:
    """Prompt for options in interactive mode."""

    # Prompt for smoothing
    while True:
        s = input("Enter strength of smoothing, 0.0 (none) to 1 (maximum) [0.5]: ").strip()
        if not s:
            break  # Use default
        try:
            sval = float(s)
        except ValueError:
            print("Invalid, please enter a number between 0.0 and 1.0.")
            continue
        if not (0.0 <= sval <= 1.0):
            print("Smoothing must be between 0.0 and 1.0.")
            continue
        ARGS.smoothing = sval
        break

    # Prompt for background
    while True:
        bg = input("Save the generated background model? (y/n) [n]: ").strip().lower()
        if not bg:
            break  # Use default
        if bg in ("y", "yes"):
            ARGS.background = True
            break
        if bg in ("n", "no", ""):
            ARGS.background = False
            break
        print("Please enter 'y' or 'n'.")


def create_siril_script(
    input_path: Path,
    output_path: Path,
    background_path: Path | None = None,
) -> Path:
    """Create the persistent Siril script for GraXpert processing.

    Args:
        input_path (Path): Path to the input TIFF file.
        output_path (Path): Path to the output file.
        background_path (Path | None): Path to the background file, if applicable.

    Returns:
        Path: Path to the created Siril script file.
    """
    timestamp = datetime.datetime.now().strftime(  # noqa: DTZ005
        "%Y%m%d_%H%M%S"
    )

    script_path: Path = input_path.parent / f"{SCRIPT_NAME}_{timestamp}.ssf"

    lines: list[str] = [
        "requires 1.4.0",
        "",
        f'load "{input_path.resolve()}"',
        "",
    ]

    command = "pyscript GraXpert-AI.py -bge -correction=subtraction"

    if ARGS.smoothing is not None:
        command += f" -smoothing={ARGS.smoothing}"

    if background_path:
        command += " -keep_bg"

    lines.extend(
        [
            command,
            "",
            # savetif appends .tif, so omit the extension.
            f'savetif "{output_path.with_suffix("").resolve()}" -deflate',
            "",
        ]
    )

    if background_path:
        # GraXpert-AI creates:
        #   <input stem>_bg.<configured Siril FITS extension>
        #
        # Omit the extension here. Siril's load command will resolve
        # the appropriate FITS extension.
        background_base = input_path.with_name(f"{input_path.stem}_bg")

        lines.extend(
            [
                f'load "{background_base.resolve()}"',
                "",
                # savetif appends .tif, so omit the extension.
                f'savetif "{background_path.with_suffix("").resolve()}" -deflate',
                "",
            ]
        )

    script_path.write_text(
        "\n".join(lines),
        encoding="utf-8",
    )

    return script_path


def run_siril(script_path: Path, working_directory: Path) -> int:
    """Run Siril with the supplied script.

    Args:
        script_path (Path): Path to the Siril script file.
        working_directory (Path): Directory where Siril will run.

    Returns:
        int: Return code from the Siril process.
    """
    command: list[str] = [
        str(SIRIL),
        "-d",
        str(working_directory),
        "-s",
        str(script_path),
    ]

    print_msg("\nLaunching Siril...\n")
    print_msg("Siril command:")

    if platform.system() == "Windows":
        display_command = " ".join(
            f'"{argument}"' if " " in argument else argument for argument in command
        )
        print_msg(f"  {display_command}")
    else:
        print_msg(f"  {' '.join(command)}")

    print()

    try:
        result = subprocess.run(
            command,
            check=False,
            stdout=subprocess.DEVNULL if ARGS.quiet else None,
            stderr=subprocess.DEVNULL if ARGS.quiet else None,
        )
    except OSError as exc:
        fatal_error(f"Unable to launch Siril:\n{exc}")

    return result.returncode


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser.

    Returns:
        argparse.ArgumentParser: Configured argument parser.
    """
    parser = argparse.ArgumentParser(
        description=("Run GraXpert background extraction through Siril.")
    )

    parser.add_argument(
        "--background",
        "--bg",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Save the generated background model, default --no-background",
    )
    parser.add_argument(
        "-i",
        "--interactive",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Prompt for background and smoothing options, default --interactive",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Suppress non-error output, default --no-quiet",
    )
    parser.add_argument(
        "--smoothing",
        type=float,
        help="Adjust the strength of smoothing, ranging from 0.0 (no smoothing) to 1 (maximum smoothing)",
    )
    parser.add_argument("-v", "--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("input", type=Path, nargs=1, help="16-bit TIFF image input file")

    return parser


def main() -> None:
    """Main program."""

    global ARGS, SIRIL

    parser: argparse.ArgumentParser = build_parser()
    ARGS = parser.parse_args()

    input_path = Path(ARGS.input[0]).expanduser().resolve()
    """Path to the input TIFF file."""
    corrected_path: Path
    """Path to the corrected TIFF file."""
    background_path: Path | None = None
    """Path to the optional background TIFF file."""

    if not input_path.exists():
        fatal_error(f"Input file does not exist:\n  {input_path}")

    if not input_path.is_file():
        fatal_error(f"Input path is not a file:\n  {input_path}")

    if input_path.suffix.lower() not in (".tif", ".tiff"):
        fatal_error(f"Input file must be a TIFF image:\n  {input_path}")

    if ARGS.smoothing is not None and not 0.0 <= ARGS.smoothing <= 1.0:
        fatal_error("Smoothing must be between 0.0 and 1.0.")

    SIRIL = set_siril_path()

    if ARGS.interactive:
        prompt_for_options()

    if ARGS.background:
        corrected_path, background_path = output_files(
            input_path,
            input_path.with_name(f"{input_path.stem}_graxpert.tif"),
            input_path.with_name(f"{input_path.stem}_graxpert_background.tif"),
        )
    else:
        corrected_path = output_files(
            input_path,
            input_path.with_name(f"{input_path.stem}_graxpert.tif"),
        )[0]

    siril_script = create_siril_script(input_path, corrected_path, background_path)

    print_msg(f"Input:       {input_path}")
    print_msg(f"Smoothing:   {ARGS.smoothing}")
    print_msg(f"Corrected:   {corrected_path}")
    if background_path:
        print_msg(f"Background:  {background_path}")
    print_msg(f"Siril script: {siril_script}")

    return_code = run_siril(
        siril_script,
        input_path.parent,
    )

    if return_code != 0:
        fatal_error(f"Siril exited with return code {return_code}.")

    if not corrected_path.exists():
        fatal_error(
            f"Siril completed, but the corrected TIFF was not created:\n  {corrected_path}\n\n"
        )

    if background_path:
        if not background_path.exists():
            fatal_error(
                f"Siril completed, but the background TIFF was not created:\n  {background_path}\n\n"
            )

        # Remove the GraXpert-generated FITS file, if it exists. GraXpert
        # creates a FITS file with the same stem as the input TIFF, but with a
        # "_bg" suffix. The extension is determined by Siril's configuration
        # (".fit", ".fits", or ".fts").
        for extension in (".fit", ".fits", ".fts"):
            background_fits = input_path.with_name(f"{input_path.stem}_bg{extension}")
            if background_fits.exists():
                background_fits.unlink()
                break

    print_msg("\nGraXpert processing completed successfully.")
    print_msg(f"Corrected TIFF: {corrected_path}")

    if background_path:
        print_msg(f"Background TIFF: {background_path}")

    print_msg(f"Siril script retained: {siril_script}")


def cli() -> None:
    """Command-line interface."""
    try:
        main()
        cleanup_and_exit(0)

    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        sys.exit(1)

    except Exception as e:  # noqa: BLE001
        fatal_error(str(e))


if __name__ == "__main__":
    cli()
