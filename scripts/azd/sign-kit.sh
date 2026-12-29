#!/bin/sh
# Signs kit/MANIFEST.json with the kit release key before the images are built.
# Runtime consumers verify publisher key, builder, version and every file digest (US-02).
set -eu
env_name=$(azd env get-value AZURE_ENV_NAME)
key="${KIT_PUBLISHER_KEY_FILE:-.azure/${env_name}/kit-publisher.pem}"
builder="${KIT_BUILDER:-azd:${env_name}}"
uv run --frozen factory kit sign --key-file "$key" --kid "$(azd env get-value KIT_PUBLISHER_KID)" --publisher-id consortium-kit-publisher --builder "$builder"
