# Upstream Dependency: Acoustics Toolbox

## Source information

| Field | Details |
| --- | --- |
| Upstream project | Acoustics Toolbox |
| Component | BELLHOP acoustic propagation model |
| Original BELLHOP developer | Michael B. Porter (Heat, Light, and Sound Research, Inc.) |
| Project website | https://oalib.hlsresearch.com/AcousticsToolbox/ |
| Imported release or commit | TODO: Record the exact release date or Git commit SHA used. |
| Original archive or repository URL | TODO: Record the exact download URL or repository used. |
| Import date | December 2026 (confirm exact date if known) |
| License | GNU General Public License (see [LICENSE](LICENSE) and original source notices for applicable terms). |
| Local location | `third_party/acoustics-toolbox/` |

## Purpose

ROAM (Regional Ocean Acoustic Modelling) uses BELLHOP as its acoustic propagation engine. The Acoustics Toolbox source code is included directly in the ROAM repository (vendored) so that BELLHOP can be compiled during the backend Docker image build.

Compiling from source allows the executable to be built for the target container architecture, rather than relying on a precompiled binary that may be incompatible with the deployment platform. Keeping a fixed copy of the source also avoids unintentional upstream version changes and removes the need to download the toolbox during each build.

## Included components

- `Bellhop/`: Fortran source files and build instructions for BELLHOP.
- `misc/`: Shared Fortran modules, routines and build instructions required by the included model.
- `LICENSE` and `README.md`: Licensing information and upstream documentation, as applicable.

## Integration and local modifications

BELLHOP is compiled from the vendored source as part of ROAM's backend Docker build. Refer to [`backend/Dockerfile`](../../backend/Dockerfile) for the compiler, dependencies and build commands.

- Source-level modifications: TODO: Confirm whether the upstream Fortran source has been modified; document any changes here.
- Build-system modifications: TODO: Confirm whether the upstream Makefiles have been modified; document any changes here.
- If only a subset of the original distribution was imported, retain the components and notices required to build and distribute it in compliance with its license.

## Updating the dependency

When updating the Acoustics Toolbox:

1. Obtain the intended release from the upstream source and record its version, source URL and, if available, archive checksum or commit SHA.
2. Compare the new source against the current vendored copy and review upstream changes.
3. Reapply and document any ROAM-specific modifications that are still required.
4. Rebuild the backend Docker image for the intended target architecture(s).
5. Run representative BELLHOP simulations through ROAM and check the resulting transmission loss against established reference outputs using appropriate numerical tolerances.
6. Update this file and commit the dependency changes separately from unrelated ROAM changes.

## Licensing and attribution

The Acoustics Toolbox is third-party software distributed under the GNU General Public License. Preserve its original copyright notices, license and applicable documentation. Distribution of source code or compiled Docker images must comply with the applicable license terms.

ROAM's inclusion of the toolbox does not imply ownership of the original Acoustics Toolbox or BELLHOP source code.
