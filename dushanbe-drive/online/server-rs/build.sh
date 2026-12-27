#!/bin/sh
# Собрать сервер в один файл без зависимостей: server/bin/dushanbe-x86_64. Нужны Rust и musl-tools:
#   rustup target add x86_64-unknown-linux-musl; apt-get install musl-tools
set -e; cd "$(dirname "$0")"; node ../tools/rules.mjs --check
RUSTFLAGS="--remap-path-prefix=${CARGO_HOME:-$HOME/.cargo}=cargo" cargo build --release --locked --target x86_64-unknown-linux-musl
mkdir -p ../server/bin; cp target/x86_64-unknown-linux-musl/release/dushanbe ../server/bin/dushanbe-x86_64.new; mv -f ../server/bin/dushanbe-x86_64.new ../server/bin/dushanbe-x86_64; chmod 755 ../server/bin/dushanbe-x86_64; ls -l ../server/bin
