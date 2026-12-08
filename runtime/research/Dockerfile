FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
ARG PROFILE_SHA256
LABEL org.quantlab2.research.profile="${PROFILE_SHA256}"
LABEL org.quantlab2.research.version="1"
RUN rm -f /etc/apt/sources.list.d/* && printf '%s\n' 'deb [check-valid-until=no] https://snapshot.debian.org/archive/debian/20261201T000000Z trixie main' > /etc/apt/sources.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends g++=4:14.2.0-1 libeigen3-dev=3.4.0-5 nlohmann-json3-dev=3.11.3-2.1 libexpat1=2.9.0-1~deb13u1 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements-linux-amd64.lock /opt/quantlab/requirements.lock
RUN python -m pip --isolated install --no-cache-dir --only-binary=:all: --require-hashes --index-url https://pypi.org/simple -r /opt/quantlab/requirements.lock \
    && python -m pip check
ENV MPLBACKEND=Agg MPLCONFIGDIR=/tmp/matplotlib HOME=/tmp PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 NUMEXPR_NUM_THREADS=2
WORKDIR /work
USER 65534:65534
