# readme-art

Generates the profile README.md and assets/*.svg at the repository root. Every word, alt text and link is in build.py; edit it there, never in README.md.

    pip install fonttools uharfbuzz
    ./fonts.sh          # fetches the pinned fonts from the npm registry into ./fonts and checks their sha256
    python3 build.py    # writes README.md and assets/; running it again gives byte-identical files

svgkit.py shapes text with HarfBuzz and outlines it with fontTools, so the SVGs carry no text or web fonts.
