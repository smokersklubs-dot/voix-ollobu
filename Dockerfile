FROM python:3.12-slim-bookworm AS compile
ENV CMAKE_BUILD_PARALLEL_LEVEL=2 CC=gcc CXX=g++ CMAKE_ARGS="-DGGML_NATIVE=OFF -DGGML_OPENMP=ON"
RUN apt-get update && apt-get install -y --no-install-recommends build-essential && rm -rf /var/lib/apt/lists/*
COPY requirements*.txt constraints-linux.txt ./
RUN pip wheel --no-cache-dir --no-binary=llama-cpp-python -c constraints-linux.txt -r requirements-models.txt -w /wheels

FROM python:3.12-slim-bookworm AS common
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
RUN groupadd -g 11001 voix && useradd --no-log-init -M -u 11001 -g voix voix && mkdir data && chown voix:voix data
COPY requirements*.txt constraints-linux.txt ./
COPY engine engine
COPY scripts scripts

FROM common AS models
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libseccomp2 libsndfile1 && rm -rf /var/lib/apt/lists/*
RUN --mount=type=bind,from=compile,source=/wheels,target=/wheels pip install --no-cache-dir --no-index --find-links=/wheels -c constraints-linux.txt -r requirements-models.txt
USER voix
CMD ["python", "-m", "engine.inference"]

FROM common AS studio
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir -c constraints-linux.txt -r requirements.txt
COPY sdk sdk
COPY demo demo
USER voix
CMD ["python", "-m", "engine.server"]
