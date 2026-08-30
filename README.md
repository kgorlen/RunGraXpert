<!--
Markdown Guide: https://www.markdownguide.org/basic-syntax/
-->
<!--
Disable markdownlint errors:
fenced-code-language MD040
no-inline-html MD033
-->
<!-- markdownlint-disable MD040 MD033-->

# Run GraXpert

Run GraXpert from Lightroom Classic or as a command.

## Overview

`rungraxpert` is a Python command-line wrapper for the GraXpert AI
background-removal tool. It accepts a TIFF image, invokes GraXpert in CLI mode
with --correction Subtraction, reads the generated FITS output, and saves a
corrected TIFF image and, optionally, the extracted background to the original
working directory.

It can be configured as a Lightroom Classic External Editor.

## Features

- Accepts a single, compressed or uncompressed TIFF input file
- Optionaly prompts interactively for smoothing and background model export settings
- Saves output as compressed TIFF files using ZIP compression

## Requirements

- Python 3.12 or newer
- GraXpert installed on the system
- Required Python dependencies installed automatically by pip or pipx

The package expects GraXpert to be installed at standard locations on Windows, MacOS, or Linux.

If your install path differs, set the `GRAXPERT_PATH` environment variable..

## Install Python

See [Python](https://www.python.org/downloads/).

## Install pipx

See [pipx](https://pypi.org/project/pipx/).

## Install GraPxert

See [GraXpert Documentation](https://graxpert.com/docs/).

## Install **rungraxpert** from `.whl` package

<pre>
<code>pipx install <i>path</i>\rungraxpert-<i>version</i>-py3-none-any.whl</code>
</pre>

For example:

<pre>
<code>pipx install <i>path</i>\rungraxpert-1.0.1-py3-none-any.whl</code>
</pre>

## Install **rungraxpert** from `.tar.gz` package

Alternatively, install **rungraxpert** from a `.tar.gz` package file:

<pre>
<code>pipx install <i>path</i>\rungraxpert-<i>version</i>.tar.gz</code>
</pre>

For example:

<pre>
<code>pipx install <i>path</i>\rungraxpert-1.0.1-.tar.gz</code>
</pre>

## Configure Adobe Lightroom Classic

*Edit -> Preferences -> External Editing -> Additional External Editor*:

Preset: GraXpert
Application: rungraxpert.exe
File Format: TIFF
Template: Filename

## Usage

**rungraxpert** [**-h**] [**--background** | **--no-background** | **--bg** |
**--no-bg**] [**-i** | **--interactive** | **--no-interactive**] [**-q** |
**--quiet** | **--no-quiet**] [**--smoothing** *SMOOTHING*] *input*

### Positional arguments

*input*
:   16-bit TIFF image input file

### Options

**-h, --help**
:   Show this help message and exit

**--background, --no-background, --bg, --no-bg**
:   Save the generated background model, default --no-background

**-i, --interactive, --no-interactive**
:   Prompt for background and smoothing options, default --interactive

**-q, --quiet, --no-quiet**
:   Suppress non-error output, default --no-quiet

**--smoothing SMOOTHING**
:   Adjust the strength of smoothing, ranging from 0.0 (no smoothing) to 1 (maximum smoothing)

## Output files

For an input such as `example.tif`, the script creates output files like:

- `example_graxpert.tif`
- `example_background.tif` (if `--background` is enabled)

If output files already exist, the script prompts to overwrite, create a new, unique filename, or abort.

## License

This project is distributed under the GNU GPL-3.0-or-later license. See `LICENSE.txt` for details.

### See Also

- [GraXpert](https://graxpert.com/)

## Author

Keith Gorlen (<kgorlen@gmail.com>)
