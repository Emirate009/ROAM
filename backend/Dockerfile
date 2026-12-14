FROM ubuntu:24.04 AS bellhop-build

RUN apt-get update \
    && apt-get install -y --no-install-recommends gfortran make \
    && rm -rf /var/lib/apt/lists/*

# Acoustics Toolbox 2026-11-24 (GPL-3.0). See third_party/acoustics-toolbox/README.md.
WORKDIR /src/at
COPY third_party/acoustics-toolbox/ ./

# Upstream's Makefile builds with -march=native, which ties the binary to the
# CPU of whatever machine ran the build. These are its gfortran flags minus the
# CPU-specific and macOS-only ones. -static means the runtime image needs no
# libgfortran. -ffree-line-length-none because some upstream lines run past
# gfortran's default 132 columns. Only libmisc and bellhop.exe are built;
# ROAM uses nothing else.
ARG AT_FFLAGS="-O3 -std=gnu -ffree-line-length-none -ffast-math -funroll-all-loops -fomit-frame-pointer -static"
RUN make -C misc    FC=gfortran FFLAGS="${AT_FFLAGS} -I../misc" libmisc.a \
    && make -C Bellhop FC=gfortran FFLAGS="${AT_FFLAGS} -I../misc" bellhop.exe \
    && install -D -m 0755 Bellhop/bellhop.exe /opt/at/bin/bellhop.exe

FROM ubuntu:24.04 AS bellhopcxx-build

RUN apt-get update \
    && apt-get install -y --no-install-recommends g++ cmake make \
    && rm -rf /var/lib/apt/lists/*

# bellhopcxx (GPL-3.0), the C++ port of BELLHOP behind ROAM Lite, and its glm
# submodule, pinned to the commits of the local build and checked by SHA-256.
# GitHub keeps every commit, so unlike the Acoustics Toolbox these are fetched
# rather than vendored. Change a commit and its checksum together.
ARG BHC_COMMIT=d28b2173c51281905963ccd6612c36015da4b623
ARG BHC_SHA256=6fd09e0424c0020480c1e284225cca5d432c571f9dbccb9e131426b52fbb6bf6
ARG GLM_COMMIT=6ad79aae3eb5bf809c30bf1168171e9e55857e45
ARG GLM_SHA256=cde98d2e33f80ba155509d543860575902118204679c19a3e032410bfef3ac2e
ADD --checksum=sha256:${BHC_SHA256} \
    https://github.com/A-New-BellHope/bellhopcuda/archive/${BHC_COMMIT}.tar.gz /tmp/bhc.tar.gz
ADD --checksum=sha256:${GLM_SHA256} \
    https://github.com/g-truc/glm/archive/${GLM_COMMIT}.tar.gz /tmp/glm.tar.gz

WORKDIR /src/bellhopcuda
RUN tar xzf /tmp/bhc.tar.gz --strip-components=1 \
    && mkdir -p glm && tar xzf /tmp/glm.tar.gz -C glm --strip-components=1

# CPU only, 2D only: ROAM runs 2D TL, and the 3D/Nx2D template code and CUDA
# would only slow the build. Release builds use -O3 and no -march=native.
# libstdc++ is linked statically, so the binary depends only on glibc, which
# this stage shares with the runtime image (both Ubuntu 24.04).
RUN cmake -S . -B build \
        -DBHC_ENABLE_CUDA=OFF -DBHC_BUILD_EXAMPLES=OFF \
        -DBHC_DIM_ENABLE_3D=OFF -DBHC_DIM_ENABLE_NX2D=OFF \
        -DCMAKE_EXE_LINKER_FLAGS="-static-libstdc++ -static-libgcc" \
    && cmake --build build --target bellhopcxx2d -j "$(nproc)" \
    && install -D -m 0755 bin/bellhopcxx2d /opt/bellhopcxx/bin/bellhopcxx2d

FROM condaforge/miniforge3:26.9.4-2

WORKDIR /roam

# Create the Conda environment
COPY backend/environment.yml /tmp/environment.yml

RUN conda env create -f /tmp/environment.yml \
    && conda clean --all --yes

# Linux BELLHOP from stage 1 (the default "bellhop" engine)
COPY --from=bellhop-build /opt/at/bin/bellhop.exe /opt/at/bin/bellhop.exe

# Linux bellhopcxx from stage 2 (the "fast" engine, ROAM Lite). No .exe suffix,
# so config.py doesn't try to run it under wine.
COPY --from=bellhopcxx-build /opt/bellhopcxx/bin/bellhopcxx2d /opt/bellhopcxx/bin/bellhopcxx2d

# Model data
COPY bellhop/grid_150m_WCFR.txt /roam/bellhop/
COPY ssp/ctd/ /roam/ssp/ctd/

# Copy the backend source code
COPY backend/ /roam/backend/

COPY bellhop/*.py /roam/bellhop/

# Set environment variables
ENV WG_DATA_ROOT=/roam
ENV WG_PORTER_BELLHOP_EXE=/opt/at/bin/bellhop.exe
ENV WG_BELLHOP_EXE=/opt/bellhopcxx/bin/bellhopcxx2d
ENV PYTHONUNBUFFERED=1

WORKDIR /roam/backend

EXPOSE 8000

# Start the backend
CMD ["conda", "run", "--no-capture-output", "-n", "roam", "hypercorn", "app.main:app", "--bind", "0.0.0.0:8000"]
