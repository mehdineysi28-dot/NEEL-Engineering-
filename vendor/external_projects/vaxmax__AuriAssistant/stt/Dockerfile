FROM nvidia/cuda:12.8.1-devel-ubuntu24.04 AS builder

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential cmake git ca-certificates libcurl4-openssl-dev && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /build
RUN git clone https://github.com/ggerganov/whisper.cpp.git --depth 1 --branch v1.7.4 .

ARG CUDA_ARCH=120

RUN cd /build && mkdir build && cd build && \
    cmake .. -DCMAKE_BUILD_TYPE=Release \
        -DGGML_CUDA=ON -DGGML_FLASH_ATTN=ON -DWHISPER_BUILD_SERVER=ON \
        -DCMAKE_CUDA_ARCHITECTURES=${CUDA_ARCH} \
        -DCMAKE_EXE_LINKER_FLAGS="-L/usr/local/cuda/lib64/stubs -lcuda" && \
    cmake --build . -j$(nproc) --target whisper-server

RUN mkdir -p /dist/lib && \
    cp /build/build/bin/whisper-server /dist/ && \
    find /build/build -name "libwhisper.so*" -exec cp -L {} /dist/lib/ \; && \
    find /build/build -name "libggml*.so*" -exec cp -L {} /dist/lib/ \;

FROM nvidia/cuda:12.8.1-runtime-ubuntu24.04

RUN apt-get update && apt-get install -y --no-install-recommends \
    libcurl4 libgomp1 curl ffmpeg && \
    rm -rf /var/lib/apt/lists/*

COPY --from=builder /dist/whisper-server /usr/local/bin/whisper-server
RUN mkdir -p /usr/local/lib
COPY --from=builder /dist/lib/ /usr/local/lib/
RUN ldconfig

COPY entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=10s --retries=5 --start-period=30s \
    CMD curl -f http://localhost:8080/ || exit 1

ENV WHISPER_MODEL=/models/ggml-large-v3-turbo.bin
ENV WHISPER_THREADS=4
ENV WHISPER_LANGUAGE=es
ENV WHISPER_BEAM_SIZE=3
ENV WHISPER_BEST_OF=3
ENV WHISPER_NO_TIMESTAMPS=1

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]