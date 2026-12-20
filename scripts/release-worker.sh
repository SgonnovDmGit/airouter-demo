#!/usr/bin/env bash
# Runs in a private staging directory on a Linux amd64 Docker host.
set -euo pipefail
umask 077
action=$1
tag=$2
commit=$3
admin=$4
root=$PWD
docker info >/dev/null
case "$action" in
  build)
    docker buildx build --platform linux/amd64,linux/arm64 --provenance=false --sbom=false \
      -f src/Dockerfile.demo -t "airouter-demo:$tag" --build-arg BASE_REGISTRY=docker.io/library \
      --build-arg "BUILD_COMMIT=${commit:0:7}" --label "org.opencontainers.image.revision=$commit" \
      --label "org.opencontainers.image.version=$tag" --label "io.airouter.admin.version=$admin" \
      --output "type=oci,dest=$root/candidate.tar" src
    ;;
  verify)
    command -v trivy >/dev/null || { echo "Install Trivy on the verification host" >&2; exit 1; }
    python3 -c 'import openai, openapi_schema_validator'
    go version
    image=$5
    expected_id=$6
    docker load -i tested.tar
    test "$(docker image inspect --format '{{.Id}}' "$image")" = "$expected_id"
    (
      cd src
      bash scripts/demo-image-scan.sh "$image"
      trivy image --scanners secret --exit-code 1 --no-progress "$image"
      POSTGRES_IMAGE=postgres:18 bash scripts/demo-image-smoke.sh "$image" "${commit:0:7}"
    )
    cd demo
    export DB_USER=airouter DB_NAME=airouter
    DB_PASSWORD=$(openssl rand -hex 32)
    MASTER_KEY=$(openssl rand -base64 32)
    ADMIN_API_KEY=$(openssl rand -hex 32)
    export DB_PASSWORD MASTER_KEY ADMIN_API_KEY
    cat > override.yml <<YAML
services:
  airouter:
    image: $image
    pull_policy: never
    ports: !override ["127.0.0.1::8080"]
  child:
    image: $image
    pull_policy: never
    ports: !override ["127.0.0.1::8080"]
  mock:
    ports: !override ["127.0.0.1::8000"]
YAML
    compose=(docker compose -p "airouter-$(openssl rand -hex 8)" -f docker-compose.yml
      -f docker-compose.chain.yml -f docker-compose.smoke.yml -f override.yml)
    trap '"${compose[@]}" down' EXIT
    "${compose[@]}" config --quiet
    "${compose[@]}" up -d --wait --wait-timeout 180
    port() { "${compose[@]}" port "$1" "$2" | cut -d: -f2; }
    python3 scripts/smoke.py --version "${tag%%-admin.*}" --contract openapi.yaml --examples \
      --ports "$(port airouter 8080)" "$(port child 8080)" "$(port mock 8000)"
    ;;
  *) exit 2 ;;
esac
