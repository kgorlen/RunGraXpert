"""
rungraxpert: Command-line wrapper for GraXpert.
"""

import argparse
import os
import platform
import subprocess
import sys
import tempfile
import time
from itertools import count
from pathlib import Path
from typing import NoReturn

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
"""Path to directory containing this Python script."""
sys.path.append(str(SCRIPT_DIR))
"""Allow runstarnet CLI to import modules from script directory."""

# pylint: disable=wrong-import-position
import numpy as np
import tifffile
from __init__ import __version__  # pylint: disable=no-name-in-module
from astropy.io import fits  # type: ignore[import-untyped]
from skimage import util

# pylint: enable=wrong-import-position

# Global Constants

SCRIPT_NAME: str = os.path.basename(__file__).split(".")[0]
"""Name of this script without .py extension."""
GRAXPERT: Path
"""Path to the GraXpert executable."""


# Global Variables
ARGS: argparse.Namespace
"""Parsed command-line arguments."""


def print_msg(msg: str = "") -> None:
    """Print message if not in quiet mode."""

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


def set_graxpert_path() -> None:
    """Set GRAXPERT to executable path.

    Raises:
        FileNotFoundError: GRAXPERT_PATH environment variable set, but file does not exist.
        OSError: Unsupported operating system.
        FileNotFoundError: GraXpert executable not found at default location.
    """

    global GRAXPERT

    # 1. Check if an environment variable is set (allows custom overrides on any OS)
    if env_path := os.environ.get("GRAXPERT_PATH"):
        path = Path(env_path)
        if path.exists():
            GRAXPERT = path
            return
        raise FileNotFoundError(
            f"GRAXPERT_PATH environment variable set to '{path}', but file does not exist."
        )

    # 2. Detect Operating System and set default paths
    system = platform.system()

    if system == "Windows":
        # Standard user-level install directory for GraXpert on Windows
        default_path = (
            Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
            / "Programs"
            / "GraXpert"
            / "GraXpert.exe"
        )
    elif system == "Darwin":  # macOS
        default_path = Path("/Applications/GraXpert.app/Contents/MacOS/GraXpert")
    elif system == "Linux":  # Linux
        default_path = Path.home() / ".local" / "bin" / "GraXpert"
    else:
        raise OSError(f"Unsupported operating system: {system}. Please set GRAXPERT_PATH manually.")

    if not default_path.exists():
        raise FileNotFoundError(
            f"GraXpert executable not found at default location: {default_path}\n"
            "Please install GraXpert there or set the GRAXPERT_PATH environment variable."
        )

    GRAXPERT = default_path
    return


def output_files(infile: Path, *outfiles: Path) -> list[Path]:
    """Return output filename list based on the input file name."""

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


def read_fits(path: Path) -> np.ndarray:
    """
    Read FITS image data.

    GraXpert can briefly leave the output file locked on Windows immediately after
    the process exits. Retry a few times for the transient WinError 32 condition
    before surfacing the exception.

    Args:
        path (Path): Path to the FITS file.

    Raises:
        ValueError: If no image data is found.
        PermissionError: If the FITS file remains locked after retries.

    Returns:
        np.ndarray: Image data as a numpy array.
    """
    data = None

    for attempt in range(1, 11):
        try:
            data = fits.getdata(path, ext=0, memmap=False)
            break
        except PermissionError as exc:
            winerror = getattr(exc, "winerror", None)
            message = str(exc).lower()
            if winerror != 32 and "being used by another process" not in message:
                raise

            time.sleep(0.25 * attempt)
            continue
    else:
        raise PermissionError

    if data is None:
        raise ValueError(f"No image data found in:\n{path}")

    data = np.asarray(data, dtype=np.float32)
    return data


def convert_fits_shape(data: np.ndarray, reference_shape: tuple) -> np.ndarray:
    """
    Convert FITS image shape to match TIFF image shape.

    Args:
        data (np.ndarray): FITS image data.
        reference_shape (tuple): Reference shape for TIFF image.

    Returns:
        np.ndarray: Converted image data.

    GraXpert stores RGB FITS as (3,H,W), while TIFF
    representation is (H,W,3).

    Raises:
        ValueError: If the image dimensions do not match.
    """

    # Convert only when necessary.
    if data.shape == reference_shape:
        return data

    if (
        data.ndim == 3
        and data.shape[0] == 3
        and data.shape[1:] == reference_shape[:2]
        and reference_shape[-1] == 3
    ):
        return np.moveaxis(data, 0, -1)

    raise ValueError(
        f"Image dimensions do not match:\n  TIFF: {reference_shape}\n  FITS: {data.shape}"
    )


def main() -> None:
    """Run GraXpert CLI on input TIFF file and convert FITS output to TIFF.

    Raises:
        FileNotFoundError: GraXpert not found.
        FileNotFoundError: Input file not found.
        ValueError: Input file is not a valid TIFF file.
        RuntimeError: Failed to generate GraXpert output.
    """
    parser = argparse.ArgumentParser(description=("Command-line wrapper for GraXpert"))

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

    global ARGS
    ARGS = parser.parse_args()
    """Parsed command-line arguments."""

    print_msg(f"GraXpert Wrapper Version {__version__}")

    set_graxpert_path()

    input_path: Path = ARGS.input[0].resolve()
    """Path to the input TIFF file."""

    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found:\n{input_path}")

    if input_path.suffix.lower() not in (".tif", ".tiff"):
        raise ValueError("Input must be a TIFF file.")

    if ARGS.interactive:
        prompt_for_options()

    workdir: Path = input_path.parent
    stem: str = input_path.stem
    input_shape: tuple[int, ...]
    """Shape of the input TIFF file."""
    corrected_tif: Path = workdir / f"{stem}_graxpert.tif"
    """Path to TIFF file with background removed."""
    background_tif: Path = workdir / f"{stem}_graxpert_background.tif"
    """Path to TIFF file containing the generated background model."""
    corrected_float: np.ndarray
    """Original image with background removed as normalized float32 array."""
    background_float: np.ndarray
    """Generated background model as normalized float32 array."""

    corrected_tif, background_tif = output_files(input_path, corrected_tif, background_tif)

    with tempfile.TemporaryDirectory() as temp_dir:
        corrected_fits: Path = Path(temp_dir) / f"{stem}_graxpert.fits"
        """Path to GraXpert FITS output file with background removed."""
        background_fits: Path = Path(temp_dir) / f"{stem}_graxpert_background.fits"
        """Path to GraXpert FITS output file containing the generated background model."""

        with tifffile.TiffFile(input_path) as tif:
            if tif.pages[0].dtype != np.uint16:
                raise ValueError(
                    f"GraXpert requires 16-bit unsigned TIFF, actual dtype: {tif.pages[0].dtype}"
                )

            input_shape = tif.pages[0].shape
            if len(input_shape) not in (2, 3):
                raise ValueError(f"Unsupported image dimensions:\n{input_shape}")

            # If original is grayscale, make it H,W,1.
            if len(input_shape) == 2:
                input_shape = input_shape + (1,)

            # GraXpert requires an uncompressed TIFF
            if tif.pages[0].compression != tifffile.COMPRESSION.NONE:
                data = tifffile.imread(input_path)
                input_path = Path(temp_dir) / f"{stem}_uncompressed.tif"
                tifffile.imwrite(input_path, data, compression='none')

        cmd: list[str] = [
            str(GRAXPERT),
            str(input_path),
            "-cli",
            "-correction",
            "Subtraction",
            "-output",
            str(corrected_fits.with_suffix("")),
        ]

        if ARGS.background:
            cmd.extend(["-bg"])

        if ARGS.smoothing is not None:
            cmd.extend(["-smoothing", str(ARGS.smoothing)])

        print_msg(f"Running: {' '.join(cmd)} ...")
        result = subprocess.run(cmd, check=False)
        if result.returncode != 0:
            fatal_error(f"GraXpert failed with return code {result.returncode}")
            if not corrected_fits.exists():
                raise RuntimeError("Failed to generate GraXpert output.")

        corrected_float = read_fits(corrected_fits)
        corrected_float = convert_fits_shape(corrected_float, input_shape)

        if ARGS.background:
            background_float = read_fits(background_fits)
            background_float = convert_fits_shape(background_float, input_shape)
            background_fits.unlink()

    # FITS files can contain NaN values or unusual floating-point ranges.
    corrected_float = np.nan_to_num(corrected_float, posinf=1.0, neginf=0.0)

    # Scale the data appropriately for a TIFF file. If FITS is 32-bit float
    # or 16-bit, convert it safely using skimage.img_as_uint for 16-bit
    # TIFFs.
    tiff_data = util.img_as_uint(corrected_float)

    # Save as a compressed TIFF file
    tifffile.imwrite(corrected_tif, tiff_data, compression="deflate")
    print_msg(f"Generated corrected image: {corrected_tif}")

    if ARGS.background:
        background_float = np.nan_to_num(background_float, posinf=1.0, neginf=0.0)  # type: ignore
        tiff_data = util.img_as_uint(background_float)
        tifffile.imwrite(background_tif, tiff_data, compression="deflate")
        print_msg(f"Generated background image: {background_tif}")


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
