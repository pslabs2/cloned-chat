
#!/usr/bin/env bash

set -euo pipefail

# Kubernetes configuration
CONTEXT="${KUBE_CONTEXT:-k3d-homelab}"
NAMESPACE="${KUBE_NAMESPACE:-cloned-chat}"
DEPLOYMENT="${KUBE_DEPLOYMENT:-backend}"
CONTAINER="${KUBE_CONTAINER:-backend}"

usage() {
    echo "Usage: $0 <pdf-file> [options]"
    echo ""
    echo "Options:"
    echo "  --collection NAME   Override collection name"
    echo "  --name NAME         Override document name"
    echo "  --model MODEL       Override embedding model"
    echo "  --replace           Replace an existing document"
    echo "  -h, --help          Show usage"
}

if [[ $# -eq 0 ]]; then
    usage
    exit 1
fi

if [[ "$1" == "--help" || "$1" == "-h" ]]; then
    usage
    exit 0
fi

PDF="$1"
shift

# Validate dependencies
if ! command -v kubectl >/dev/null 2>&1; then
    echo "Error: kubectl is not installed" >&2
    exit 1
fi

# Validate document
if [[ ! -f "$PDF" || ! -r "$PDF" ]]; then
    echo "Error: Cannot read file: $PDF" >&2
    exit 1
fi

# Infer collection and document names
PDF="$(realpath "$PDF")"
COLLECTION="$(basename "$(dirname "$PDF")")"
NAME="$(basename "$PDF")"

EXTRA_ARGS=()

# Parse optional arguments
while [[ $# -gt 0 ]]; do
    case "$1" in
        --collection|--name|--model)
            if [[ $# -lt 2 || -z "$2" || "$2" == --* ]]; then
                echo "Error: $1 requires a value" >&2
                exit 1
            fi

            case "$1" in
                --collection) COLLECTION="$2" ;;
                --name) NAME="$2" ;;
                --model) EXTRA_ARGS+=(--model "$2") ;;
            esac

            shift 2
            ;;
        --replace)
            EXTRA_ARGS+=(--replace)
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Error: Unknown argument: $1" >&2
            exit 1
            ;;
    esac
done

echo "==> Ingesting knowledge document"
echo "    File:       $PDF"
echo "    Collection: $COLLECTION"
echo "    Document:   $NAME"
echo "    Context:    $CONTEXT"
echo "    Namespace:  $NAMESPACE"
echo "    Deployment: $DEPLOYMENT"
echo "    Container:  $CONTAINER"
echo ""

# Verify backend deployment is available
kubectl --context "$CONTEXT" \
    -n "$NAMESPACE" \
    get deployment "$DEPLOYMENT" >/dev/null

# Stream PDF into the backend container.
# Reuse existing PostgreSQL and Ollama configuration.
kubectl --context "$CONTEXT" \
    -n "$NAMESPACE" \
    exec -i "deployment/$DEPLOYMENT" \
    -c "$CONTAINER" -- \
    sh -c '
        set -eu

        tmp=$(mktemp /tmp/knowledge.XXXXXX)
        trap "rm -f \"$tmp\"" EXIT

        cat > "$tmp"

        python -m app.knowledge_cli ingest "$tmp" "$@"
    ' sh \
    --collection "$COLLECTION" \
    --name "$NAME" \
    "${EXTRA_ARGS[@]}" < "$PDF"

echo ""
echo "==> Knowledge ingestion completed successfully"
