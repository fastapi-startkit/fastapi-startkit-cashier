#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUMP_TYPE=""
DRY_RUN=false
TEST_PYPI=false
PYPI_CREDENTIAL_SOURCE=""

usage() {
    cat <<'EOF'
Usage: ./bin/release.sh [BUMP_TYPE] [OPTIONS]

Run checks, package, and release fastapi-startkit-cashier to PyPI.

Arguments:
  BUMP_TYPE     Version bump passed to `uv version --bump` (default: patch).
                Examples: patch, minor, major, alpha, beta, rc, stable, post, dev.

Options:
  --dry-run     Run validation, lint/format/typecheck/tests, and distribution build
                without bumping version, committing, pushing, tagging, or uploading.
  --testpypi    Publish built distributions to TestPyPI without bumping version,
                committing, tagging, pushing, or creating a GitHub release.
  -h, --help    Show this help message and exit.

Credentials:
  Resolved automatically in order from UV_PUBLISH_TOKEN, UV_PUBLISH_USERNAME/UV_PUBLISH_PASSWORD,
  PYPI_TOKEN (or TEST_PYPI_TOKEN with --testpypi), TWINE_PASSWORD, or ~/.pypirc ([pypi]/[testpypi]).
EOF
}

parse_args() {
    while [ $# -gt 0 ]; do
        case "$1" in
            --dry-run)
                DRY_RUN=true
                ;;
            --testpypi)
                TEST_PYPI=true
                ;;
            -h|--help)
                usage
                exit 0
                ;;
            -*)
                echo "Error: unknown option '$1'" >&2
                usage >&2
                exit 1
                ;;
            *)
                if [ -n "$BUMP_TYPE" ]; then
                    echo "Error: unexpected argument '$1'" >&2
                    usage >&2
                    exit 1
                fi
                BUMP_TYPE="$1"
                ;;
        esac
        shift
    done

    BUMP_TYPE="${BUMP_TYPE:-patch}"
}

require_clean_tree() {
    if [ -n "$(git status --porcelain)" ]; then
        echo "Error: git working tree is not clean. Commit or stash changes first." >&2
        exit 1
    fi
}

require_main_branch() {
    local current_branch
    current_branch="$(git rev-parse --abbrev-ref HEAD)"
    if [ "$current_branch" != "main" ]; then
        echo "Error: releases must be run from the 'main' branch (current: '$current_branch')." >&2
        exit 1
    fi
}

run_checks() {
    echo "🔍 Running ruff check..."
    uv run ruff check .

    echo "🔍 Running ruff format check..."
    uv run ruff format --check .

    echo "🔍 Running pyrefly type check..."
    uv run pyrefly check

    echo "🧪 Running pytest..."
    uv run pytest
}

read_pypirc_credentials() {
    local section="$1"
    local pypirc="${PYPIRC_PATH:-$HOME/.pypirc}"

    if [ ! -f "$pypirc" ]; then
        return 1
    fi

    local creds
    creds="$(uv run python - "$pypirc" "$section" <<'PY'
import configparser
import sys

pypirc_path, section = sys.argv[1], sys.argv[2]
parser = configparser.ConfigParser(interpolation=None)
parser.read(pypirc_path)

if not parser.has_section(section):
    sys.exit(1)

password = parser.get(section, "password", fallback="").strip()
if not password:
    sys.exit(1)

username = parser.get(section, "username", fallback="__token__").strip() or "__token__"
print(username)
print(password)
PY
)" || return 1

    local username=""
    local password=""
    {
        IFS= read -r username
        IFS= read -r password
    } <<< "$creds"

    if [ -z "$password" ]; then
        return 1
    fi

    if [ "$username" = "__token__" ]; then
        export UV_PUBLISH_TOKEN="$password"
    else
        export UV_PUBLISH_USERNAME="$username"
        export UV_PUBLISH_PASSWORD="$password"
    fi

    return 0
}

resolve_pypi_credentials() {
    local section="pypi"
    if [ "$TEST_PYPI" = true ]; then
        section="testpypi"
    fi

    if [ -n "${UV_PUBLISH_TOKEN:-}" ]; then
        PYPI_CREDENTIAL_SOURCE="UV_PUBLISH_TOKEN"
        return 0
    fi

    if [ -n "${UV_PUBLISH_USERNAME:-}" ] && [ -n "${UV_PUBLISH_PASSWORD:-}" ]; then
        PYPI_CREDENTIAL_SOURCE="UV_PUBLISH_USERNAME/UV_PUBLISH_PASSWORD"
        return 0
    fi

    if [ "$TEST_PYPI" = true ] && [ -n "${TEST_PYPI_TOKEN:-}" ]; then
        export UV_PUBLISH_TOKEN="$TEST_PYPI_TOKEN"
        PYPI_CREDENTIAL_SOURCE="TEST_PYPI_TOKEN"
        return 0
    fi

    if [ "$TEST_PYPI" = false ] && [ -n "${PYPI_TOKEN:-}" ]; then
        export UV_PUBLISH_TOKEN="$PYPI_TOKEN"
        PYPI_CREDENTIAL_SOURCE="PYPI_TOKEN"
        return 0
    fi

    if [ -n "${TWINE_PASSWORD:-}" ]; then
        if [ -z "${TWINE_USERNAME:-}" ] || [ "$TWINE_USERNAME" = "__token__" ]; then
            export UV_PUBLISH_TOKEN="$TWINE_PASSWORD"
        else
            export UV_PUBLISH_USERNAME="$TWINE_USERNAME"
            export UV_PUBLISH_PASSWORD="$TWINE_PASSWORD"
        fi
        PYPI_CREDENTIAL_SOURCE="TWINE_PASSWORD"
        return 0
    fi

    if read_pypirc_credentials "$section"; then
        PYPI_CREDENTIAL_SOURCE="${PYPIRC_PATH:-~/.pypirc} [$section]"
        return 0
    fi

    if [ -n "${ACTIONS_ID_TOKEN_REQUEST_URL:-}" ]; then
        PYPI_CREDENTIAL_SOURCE="GitHub Actions trusted publishing"
        return 0
    fi

    if [ -n "${UV_KEYRING_PROVIDER:-}" ] && [ "$UV_KEYRING_PROVIDER" != "disabled" ]; then
        PYPI_CREDENTIAL_SOURCE="keyring ($UV_KEYRING_PROVIDER)"
        return 0
    fi

    PYPI_CREDENTIAL_SOURCE=""
    return 1
}

require_pypi_credentials() {
    if ! resolve_pypi_credentials; then
        local section="pypi"
        local token_var="PYPI_TOKEN"
        if [ "$TEST_PYPI" = true ]; then
            section="testpypi"
            token_var="TEST_PYPI_TOKEN"
        fi
        echo "Error: no PyPI credentials found. Set UV_PUBLISH_TOKEN, $token_var, TWINE_PASSWORD, or configure [$section] in ~/.pypirc." >&2
        exit 1
    fi
    echo "🔑 Using PyPI credentials from $PYPI_CREDENTIAL_SOURCE"
}

build_distributions() {
    echo "📦 Building wheel and sdist..."
    rm -rf dist/
    uv build
}

commit_release() {
    local version="$1"
    echo "📌 Committing release v$version..."
    git add pyproject.toml uv.lock
    git commit -m "chore: release v$version"
}

publish_distributions() {
    if [ "$TEST_PYPI" = true ]; then
        echo "📤 Publishing to TestPyPI (credentials: $PYPI_CREDENTIAL_SOURCE)..."
        uv publish --publish-url https://test.pypi.org/legacy/
    else
        echo "📤 Publishing to PyPI (credentials: $PYPI_CREDENTIAL_SOURCE)..."
        uv publish
    fi
}

create_tag_and_github_release() {
    local version="$1"
    local prev_tag
    local changelog_file

    prev_tag="$(git describe --tags --abbrev=0 2>/dev/null || echo "")"

    echo "🏷️ Creating git tag v$version..."
    git tag "v$version"

    echo "⬆️ Pushing commits + tags..."
    git push origin main
    git push origin "v$version"

    echo "🚀 Creating GitHub release..."
    changelog_file="$(mktemp)"
    trap 'rm -f "$changelog_file"' RETURN

    if [ -n "$prev_tag" ]; then
        git log "$prev_tag..HEAD" --pretty=format:"- %s" > "$changelog_file"
    else
        git log --pretty=format:"- %s" > "$changelog_file"
    fi

    gh release create "v$version" \
        --title "v$version" \
        --notes-file "$changelog_file"
}

main() {
    parse_args "$@"

    cd "$ROOT_DIR"

    if [ ! -f "pyproject.toml" ]; then
        echo "Error: pyproject.toml not found in $ROOT_DIR." >&2
        exit 1
    fi

    echo "🚀 Starting release process with $BUMP_TYPE bump..."

    require_clean_tree

    if [ "$DRY_RUN" = false ] && [ "$TEST_PYPI" = false ]; then
        require_main_branch
    fi

    if [ "$DRY_RUN" = false ]; then
        require_pypi_credentials
    fi

    run_checks

    if [ "$DRY_RUN" = true ]; then
        local next_version
        next_version="$(uv version --bump "$BUMP_TYPE" --dry-run --short)"
        echo "   [dry-run] Current version: $(uv version --short) -> next version: $next_version"
        if resolve_pypi_credentials; then
            echo "   [dry-run] PyPI credentials: found ($PYPI_CREDENTIAL_SOURCE)"
        else
            echo "   [dry-run] PyPI credentials: not found (set UV_PUBLISH_TOKEN, PYPI_TOKEN, or ~/.pypirc)"
        fi
        build_distributions
        echo "✅ Dry-run complete: v$next_version (no version bumped, nothing committed, pushed, or uploaded)"
        exit 0
    fi

    if [ "$TEST_PYPI" = true ]; then
        local current_version
        current_version="$(uv version --short)"
        build_distributions
        publish_distributions
        echo "✅ TestPyPI upload complete: v$current_version"
        exit 0
    fi

    echo "   Bumping version..."
    uv version --bump "$BUMP_TYPE"
    local version
    version="$(uv version --short)"

    build_distributions
    commit_release "$version"
    publish_distributions
    create_tag_and_github_release "$version"

    echo "✅ Release complete: v$version"
}

main "$@"
