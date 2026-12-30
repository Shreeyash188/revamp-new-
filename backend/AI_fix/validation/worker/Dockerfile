# Build with a trusted, locally provisioned Python 3.11+ toolchain image.
# The context must contain only this recipe and a clean, prepared snapshot.
ARG TOOLCHAIN
FROM ${TOOLCHAIN}
COPY snapshot/ /snapshot/
USER 65534:65534
