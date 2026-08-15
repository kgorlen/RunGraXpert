"""
                         STITCHED TIFF
                              │
                 ┌────────────┴────────────┐
                 │                         │
                 ▼                         │
              StarNet #1                   │
                 │                         │
                 ▼                         │
             STARLESS 1                    │
                 │                         │
                 ▼                         │
             GraXpert                      │
                 │                         │
                 ▼                         │
              GRADIENT                     │
                 │                         │
                 └────────────┐            │
                              ▼            ▼
                           STITCHED - GRADIENT
                                   │
                                   ▼
                               CORRECTED
                                   │
                                   ▼
                              StarNet #2
                                   │
                    ┌──────────────┼──────────────┐
                    │              │              │
                    ▼              ▼              ▼
                STARLESS 2      STARS 2         MASK 2
                             Screen blend   Linear Dodge
                                            (Add) blend
"""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import tifffile
from astropy.io import fits  # type: ignore[import-untyped]

# ============================================================
# CONSTANTS
# ============================================================

UINT16_MAX: float = 65535.0
"""16-bit unsigned int to normalized float conversion factor."""
STARNET = Path(r"C:\Program Files\StarNet2\bin\starnet2.exe")
"""Path to the StarNet2 executable."""
GRAXPERT = Path.home() / "AppData" / "Local" / "Programs" / "GraXpert" / "GraXpert.exe"
"""Path to the GraXpert executable."""


def run_program(command: list[str], description: str) -> None:
    """
    Run an external program and raise an error if it fails.

    Args:
        command (list[str]): Command to run and arguments.
        description (str): Description of the program being run.

    Raises:
        RuntimeError: If the program fails to run.
    """
    print()
    print("=" * 72)
    print(description)
    print("=" * 72)

    print(" ".join(f'"{x}"' if " " in str(x) else str(x) for x in command))

    print()

    result = subprocess.run(command)  # noqa: PLW1510

    if result.returncode != 0:
        raise RuntimeError(f"{description} failed (exit code {result.returncode})")


def read_tiff(path: Path) -> np.ndarray:
    """
    Read TIFF image file date and return as numpy array.

    Args:
        path (Path): TIFF file path.

    Raises:
        ValueError: If no image data is found.

    Returns:
        np.ndarray: Image data as a numpy array.
    """
    data = tifffile.imread(path)

    if data is None:
        raise ValueError(f"No image data found in:\n{path}")

    print(f"Reading {path.name}: shape={data.shape}, dtype={data.dtype}")

    return data


def write_tiff(path: Path, data: np.ndarray, compression=None):
    """
    Write float32 image data as 16-bit TIFF.

    compression=None is intentional.

    GraXpert 3.0.2 cannot read the LZW TIFF produced by
    StarNet2 unless its bundled environment has imagecodecs.
    """

    data = np.asarray(data, dtype=np.float32)

    if not np.all(np.isfinite(data)):
        raise ValueError(f"{path.name}: image contains NaN or infinite values")

    data = np.clip(data, 0.0, UINT16_MAX)

    output = np.rint(data).astype(np.uint16)

    if output.ndim == 3 and output.shape[-1] == 3:
        photometric = "rgb"
    else:
        photometric = "minisblack"

    tifffile.imwrite(path, output, photometric=photometric, compression=compression)

    print(f"Wrote {path.name}: shape={output.shape}, dtype=uint16")


def read_fits(path: Path) -> np.ndarray:
    """
    Read FITS image data

    Args:
        path (Path): Path to the FITS file.

    Raises:
        ValueError: If no image data is found.

    Returns:
        np.ndarray: Image data as a numpy array.
    """

    data = fits.getdata(path, ext=0)

    if data is None:
        raise ValueError(f"No image data found in:\n{path}")

    data = np.asarray(data, dtype=np.float32)

    print(
        f"Reading {path.name}: "
        f"shape={data.shape}, "
        f"dtype={data.dtype}, "
        f"min={np.nanmin(data):.8g}, "
        f"max={np.nanmax(data):.8g}"
    )

    return data


def convert_fits_shape(data: np.ndarray, reference_shape: tuple) -> np.ndarray:
    """
    Convert FITS image shape to match TIFF image shape.

    Args:
        data (np.ndarray): FITS image data.
        reference_shape (tuple): Reference shape for TIFF image.

    Returns:
        np.ndarray: Converted image data.

    GraXpert stores RGB FITS as (3,H,W), while our TIFF
    representation is (H,W,3).

    Convert only when necessary.

    """

    if data.shape == reference_shape:
        return data

    if (
        data.ndim == 3
        and data.shape[0] == 3
        and data.shape[1:] == reference_shape[:2]
        and reference_shape[-1] == 3
    ):
        print("Converting FITS RGB layout (3,H,W) -> (H,W,3)")

        return np.moveaxis(data, 0, -1)

    raise ValueError(
        f"Image dimensions do not match:\n  TIFF: {reference_shape}\n  FITS: {data.shape}"
    )


def decompress_tiff(input_path: Path, output_path: Path) -> None:
    """
    Decompress TIFF image file

    Args:
        input_path (Path): Compressed TIFF file.
        output_path (Path): Decompressed TIFF file.

    This requires imagecodecs in Python environment.
    """
    print()
    print("Reading StarNet2 LZW TIFF...")
    data = read_tiff(input_path)
    print("Rewriting StarNet2 result as uncompressed TIFF...")
    write_tiff(output_path, data, compression=None)


def run_starnet(
    input_path: Path,
    starless_path: Path,
    stars_path: Path | None = None,
    mask_path: Path | None = None,
) -> None:
    """
    Run StarNet2 and decompress the output.

    Args:
        input_path (Path): Path to the input TIFF file.
        starless_path (Path): Path to the output starless TIFF file.
        stars_path (Path): Path to the output stars TIFF file (Optional).
        mask_path (Path): Path to the output mask TIFF file (Optional).

    Raises:
        RuntimeError: If StarNet2 fails to create the temporary LZW file.

    StarNet2 always writes LZW-compressed TIFF.
    """

    cmd: list[str] = [
        str(STARNET),
        "-i",
        str(input_path),
        "-o",
        str(starless_path),
    ]

    if stars_path is not None:
        cmd.extend(["-n", str(stars_path)])
    if mask_path is not None:
        cmd.extend(["-m", str(mask_path)])

    run_program(cmd, f"StarNet2: {starless_path.name}")

    if not starless_path.exists():
        raise RuntimeError("StarNet2 did not create output file")


def report_range(name: str, data: np.ndarray) -> None:
    """Report image data statistics.

    Args:
        name (str): Image data name.
        data (np.ndarray): Image data.
    """
    data = np.asarray(data, dtype=np.float32)

    print()
    print(name)
    print(f"  min     = {np.nanmin(data):.8g}")
    print(f"  max     = {np.nanmax(data):.8g}")
    print(f"  0.1%    = {np.percentile(data, 0.1):.8g}")
    print(f"  1%      = {np.percentile(data, 1):.8g}")
    print(f"  median  = {np.median(data):.8g}")
    print(f"  99%     = {np.percentile(data, 99):.8g}")
    print(f"  99.9%   = {np.percentile(data, 99.9):.8g}")


# ============================================================
# MAIN
# ============================================================


def main() -> None:

    parser = argparse.ArgumentParser(
        description=("Milky Way star/starless processing using StarNet2, GraXpert AI and NumPy.")
    )

    parser.add_argument("input", type=Path, help="Input stitched 16-bit TIFF")

    parser.add_argument(
        "--keep-temp",
        action="store_true",
        help=("Keep preliminary starless and corrected TIFF files"),
    )

    args = parser.parse_args()
    """Parsed command-line arguments."""
    input_path: Path = args.input.resolve()
    """Path to the input TIFF file."""

    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found:\n{input_path}")

    if input_path.suffix.lower() not in (".tif", ".tiff"):
        raise ValueError("Input must be a TIFF file.")

    if not STARNET.exists():
        raise FileNotFoundError(f"StarNet2 not found:\n{STARNET}")

    if not GRAXPERT.exists():
        raise FileNotFoundError(f"GraXpert not found:\n{GRAXPERT}")

    workdir: Path = input_path.parent
    stem: str = input_path.stem

    starless1: Path = workdir / f"{stem}_starless1.tif"
    """Path to starless image input to GraXpert."""
    graxpert_output: Path = workdir / f"{stem}_graxpert.fits"
    """Path to GraXpert output file with gradient removed (not used)."""
    graxpert_background: Path = workdir / f"{stem}_graxpert_background.fits"
    """Path to GraXpert background (gradient) file."""
    gradient_tif: Path = workdir / f"{stem}_gradient.tif"
    """Path to gradient TIFF file for inspection."""
    corrected: Path = workdir / f"{stem}_corrected.tif"
    """Path to input image with gradient removed."""
    starless: Path = workdir / f"{stem}_starless.tif"
    """Path to final starless image."""
    stars: Path = workdir / f"{stem}_stars.tif"
    """Path to extracted stars image for Ps Screen blend mode."""
    starmask: Path = workdir / f"{stem}_starmask.tif"
    """Path to corrected image - starless image for Ps Linear Dodge (Add) blend mode."""

    original_16: np.ndarray
    """Original image as uint16 array."""
    background: np.ndarray
    """GraXpert background as normalized float32 array."""
    original_float: np.ndarray
    """Original image as unnormalized float32 array."""
    original_norm: np.ndarray
    """Original image as normalized float32 array."""
    corrected_float: np.ndarray
    """Original image with background removed as normalized float32 array."""
    gradient_16: np.ndarray
    """Gradient image as uint16 array."""
    corrected_16: np.ndarray
    """Corrected image as uint16 array."""

    print()
    print("=" * 72)
    print("MILKY WAY STAR / STARLESS PROCESSOR")
    print("=" * 72)

    print(f"Input:\n  {input_path}")
    print(f"\nStarNet2:\n  {STARNET}")
    print(f"\nGraXpert:\n  {GRAXPERT}")

    # ========================================================
    # READ ORIGINAL
    # ========================================================

    original_16 = read_tiff(input_path)

    # --------------------------------------------------------
    # This workflow assumes 16-bit TIFF.
    # This is important because GraXpert
    # converts uint16 to value / 65535.
    # --------------------------------------------------------

    if original_16.dtype != np.uint16:
        raise ValueError(
            f"This program expects a 16-bit unsigned TIFF.\nActual dtype: {original_16.dtype}"
        )

    if original_16.ndim not in (2, 3):
        raise ValueError(f"Unsupported image dimensions:\n{original_16.shape}")

    print(
        f"\nOriginal image:"
        f"\n  shape = {original_16.shape}"
        f"\n  dtype = {original_16.dtype}"
        f"\n  min   = {original_16.min()}"
        f"\n  max   = {original_16.max()}"
    )

    # ========================================================
    # STEP 1
    #
    # ORIGINAL -> STARNET -> STARLESS with BACKGROUND
    #
    # This image is used only to let GraXpert estimate
    # the background without stars.
    # ========================================================

    with tempfile.TemporaryDirectory() as temp_dir:
        temp_file_path: Path = Path(temp_dir) / "starless_temp.tif"
        run_starnet(input_path, temp_file_path)
        decompress_tiff(temp_file_path, starless1)

    # ========================================================
    # STEP 2
    #
    # STARLESS + BACKGROUND -> GRAXPERT
    #
    # GraXpert generates:
    #
    #   _graxpert.fits
    #   _graxpert_background.fits
    #
    # The latter is the background model.
    # ========================================================

    # Remove stale output files.

    for path in (graxpert_output, graxpert_background):
        if path.exists():
            path.unlink()

    run_program(
        [
            str(GRAXPERT),
            str(starless1),
            "-cli",
            "-correction",
            "Subtraction",
            "-bg",
            "-output",
            str(workdir / f"{stem}_graxpert"),
        ],
        "GraXpert AI background extraction",
    )

    if not graxpert_background.exists():
        raise RuntimeError(
            f"GraXpert did not create the expected background model:\n{graxpert_background}"
        )

    print()
    print("GraXpert background:")
    print(f"  {graxpert_background}")

    if graxpert_output.exists():
        print("GraXpert corrected image:")
        print(f"  {graxpert_output}")

    # ========================================================
    # STEP 3
    #
    # READ GRAXPERT BACKGROUND
    # ========================================================

    background = read_fits(graxpert_background)

    # If original is grayscale, make it H,W,1.

    if original_16.ndim == 2:
        original_float = original_16.astype(np.float32)[:, :, np.newaxis]

    else:
        original_float = original_16.astype(np.float32)

    # Match FITS shape to our image.

    background = convert_fits_shape(background, original_float.shape)

    # ========================================================
    # NUMERICAL DOMAIN
    #
    # GraXpert converts uint16 TIFF to:
    #
    #       float32 / 65535
    #
    # Therefore we do exactly the same.
    # ========================================================

    original_norm = original_float / UINT16_MAX

    print()
    print("Numerical domains:")

    print(
        f"  Original normalized: {np.nanmin(original_norm):.8f} ... {np.nanmax(original_norm):.8f}"
    )

    print(f"  Background:          {np.nanmin(background):.8f} ... {np.nanmax(background):.8f}")

    # ========================================================
    # STEP 3A
    #
    # APPLY EXACT GRAXPERT SUBTRACTION
    #
    # GraXpert source:
    #
    #   mean = np.mean(background)
    #
    #   image = image - background + mean
    #
    #   clip 0..1
    # ========================================================

    background_mean: float = np.mean(background)

    print()
    print("GraXpert background mean:")
    print(f"  {background_mean:.10f}")

    corrected_float = original_norm - background + background_mean
    corrected_float = np.clip(corrected_float, 0.0, 1.0)

    report_range("CORRECTED", corrected_float)

    # ========================================================
    # SAVE GRADIENT
    #
    # This is only for inspection/use in Photoshop/etc.
    # It is converted from 0..1 to 16-bit TIFF.
    # ========================================================

    gradient_16 = np.clip(background, 0.0, 1.0) * UINT16_MAX

    write_tiff(gradient_tif, gradient_16, compression='lzw')

    # ========================================================
    # SAVE CORRECTED IMAGE
    # ========================================================

    corrected_16 = corrected_float * UINT16_MAX

    # Remove grayscale channel dimension.

    if corrected_16.ndim == 3 and corrected_16.shape[-1] == 1:
        corrected_16 = corrected_16[:, :, 0]

    write_tiff(corrected, corrected_16, compression='lzw')

    # ========================================================
    # STEP 4
    #
    # CORRECTED ORIGINAL -> STARNET -> FINAL STARLESS, STARS, and STARMASK.
    # ========================================================

    run_starnet(corrected, starless, stars, starmask)

    print()
    print("=" * 72)
    print("STATISTICS")
    print("=" * 72)

    starless_data: np.ndarray = read_tiff(starless).astype(np.float32)
    report_range("STARLESS", starless_data / 65535.0)

    stars_data: np.ndarray = read_tiff(stars).astype(np.float32)
    report_range("STARS", stars_data / 65535.0)

    starmask_data: np.ndarray = read_tiff(starmask).astype(np.float32)
    report_range("STARMASK", starmask_data / 65535.0)

    # ========================================================
    # COMPLETE
    # ========================================================

    print()
    print("=" * 72)
    print("PROCESSING COMPLETE")
    print("=" * 72)

    print()
    print("Final starless:")
    print(f"  {starless}")

    print()
    print("Final stars:")
    print(f"  {stars}")

    print()
    print("Final starmask:")
    print(f"  {starmask}")

    print()
    print("GraXpert gradient:")
    print(f"  {gradient_tif}")

    if args.keep_temp:
        print()
        print("Corrected original:")
        print(f"  {corrected}")

    print()


def cli() -> None:
    """Command-line interface."""
    try:
        main()

    except KeyboardInterrupt:
        print("\nCancelled.")
        sys.exit(1)

    except Exception as exc:  # noqa: BLE001
        print("\nERROR:", file=sys.stderr)
        print(str(exc), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    cli()
