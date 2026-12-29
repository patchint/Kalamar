# Kalamar — Linux experimental fork

This fork extends upstream Kalamar with an optional RomFS image
import mechanism for locally exported, verified images.

## Changes

- Native Linux launcher builds.
- Optional RomFS image import.
- SHA-256 and image-size checks.
- Structural RomFS validation.
- Automated Linux builds and experimental releases.

## Download

https://github.com/patchint/Kalamar/releases

## Linux installation

Download the Linux archive and its SHA-256 checksum.

Verify the archive:

    sha256sum -c kalamar-linux-x86_64.tar.gz.sha256

Extract and start the launcher:

    tar -xzf kalamar-linux-x86_64.tar.gz
    cd kalamar
    ./kalamar

System dependencies are documented in the upstream LINUX.md.

## Security and integrity

The optional importer checks the image against a locally generated
LibHac export receipt.

This receipt is not a digital signature and does not independently
establish the authenticity of the source data.

The importer remains experimental.

## Build from source

    cd launcher
    npm ci
    npx tauri build --no-bundle

## Related project

https://github.com/patchint/NxExtractor

## Credits

Based on CyriacFR/Kalamar and its contributors.

This unofficial fork contains no proprietary game files or keys.
Original upstream license and copyright notices are preserved.
