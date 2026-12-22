FROM rust:1.88.0-bookworm AS build
WORKDIR /src
COPY . .
RUN cargo build --release --locked -p chronos-cli
FROM debian:bookworm-slim
COPY --from=build /src/target/release/chronos /usr/local/bin/chronos
WORKDIR /lab
COPY examples examples
USER 65532:65532
ENTRYPOINT ["chronos"]
CMD ["check","examples/retry.json","--expect","at_most_once"]
