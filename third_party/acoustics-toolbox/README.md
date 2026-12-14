# Acoustics Toolbox (BELLHOP only)

Source for Michael Porter's BELLHOP, which the backend Docker image compiles
for Linux (see `backend/Dockerfile`, stage `bellhop-build`).

- **Release:** `at_2026_11_24.zip`
- **From:** http://oalib.hlsresearch.com/AcousticsToolbox/
- **SHA-256 of that zip:** `37db2664ecc94ca629af1f4e89bf4e80dc8762587f0b77c8c1cfa06b4c4ae311`
- **License:** GPL-3.0, see `LICENSE`

Only the files BELLHOP needs are kept, and they are unmodified:

- `Bellhop/`: every `.f90` and the `Makefile`
- `misc/`: every `.f90` and the `Makefile`

The release's docs, PDFs, tests, the other models (Kraken, Scooter, and so on)
and the `influence3D copy*.f90` scratch files were left out.

## Updating

oalib only hosts the latest release, which is why the source is kept here.
To move to a newer one:

1. Download the new zip and unpack it.
2. Replace `Bellhop/` and `misc/` here with the new `.f90` files and Makefiles.
3. Update the release name and checksum above.
4. Rebuild your local `../at` from the same release so results on your Mac
   match results from the container.
