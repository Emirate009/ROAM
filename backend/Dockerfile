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

FROM condaforge/miniforge3:26.9.4-2

WORKDIR /roam

# Create the Conda environment
COPY backend/environment.yml /tmp/environment.yml

RUN conda env create -f /tmp/environment.yml \
    && conda clean --all --yes

# Linux BELLHOP from stage 1 (the default "bellhop" engine)
COPY --from=bellhop-build /opt/at/bin/bellhop.exe /opt/at/bin/bellhop.exe

# Model data
COPY bellhop/grid_150m_WCFR.txt /roam/bellhop/
COPY ssp/ctd/ /roam/ssp/ctd/

# Copy the backend source code
COPY backend/ /roam/backend/

COPY bellhop/*.py /roam/bellhop/

# Set environment variables
ENV WG_DATA_ROOT=/roam
ENV WG_PORTER_BELLHOP_EXE=/opt/at/bin/bellhop.exe
ENV PYTHONUNBUFFERED=1

WORKDIR /roam/backend

EXPOSE 8000

# Start the backend
CMD ["conda", "run", "--no-capture-output", "-n", "roam", "hypercorn", "app.main:app", "--bind", "0.0.0.0:8000"]
