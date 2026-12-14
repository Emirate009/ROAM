FROM condaforge/miniforge3:26.9.4-2

WORKDIR /roam

# Create the Conda environment
COPY backend/environment.yml /tmp/environment.yml

RUN conda env create -f /tmp/environment.yml \
    && conda clean --all --yes

# Copy the backend source code
COPY backend/ /roam/backend/

COPY bellhop/*.py /roam/bellhop/

# Set environment variables
ENV WG_DATA_ROOT=/roam
ENV PYTHONUNBUFFERED=1

WORKDIR /roam/backend

EXPOSE 8000

# Start the backend
CMD ["conda", "run", "--no-capture-output", "-n", "roam", "hypercorn", "app.main:app", "--bind", "0.0.0.0:8000"]