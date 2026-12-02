#!/bin/sh
# Exit immediately if a command exits with a non-zero status
set -e

echo "Starting system dependency installation..."
echo "System information:"
cat /etc/os-release || true
uname -a || true

# Network recovery is separate from dpkg configuration. APT's normal
# signature and package hash checks remain enabled.
apt_packages_installed() {
    for package in "$@"; do
        status=$(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null) || return 1
        [ "$status" = installed ] || return 1
    done
}

apt_recommends=true
# GitHub's regional EC2 mirrors can serve valid indexes while individual
# package downloads stall. Retry via Ubuntu's official archive with a separate
# signed source list, keeping the same suite/architecture and APT verification.
# Do not change the runner's system sources, use stale indexes, or retry dpkg.
ubuntu_official_fallback() (
    [ "${GITHUB_ACTIONS:-}" = true ] && [ "${RUNNER_ENVIRONMENT:-}" = github-hosted ] || {
        echo "APT_FALLBACK_NOT_HOSTED: official fallback requires explicit hosted runner context" >&2
        exit 100
    }
    . /etc/os-release
    [ "${ID:-}" = ubuntu ] || exit 100
    case "${VERSION_CODENAME:-}" in ''|*[!a-z]*) exit 100 ;; esac
    arch=$(dpkg --print-architecture)
    case "$arch" in
        amd64|i386) archive=https://archive.ubuntu.com/ubuntu; security=https://security.ubuntu.com/ubuntu ;;
        arm64|armhf|ppc64el|s390x|riscv64) archive=https://ports.ubuntu.com/ubuntu-ports; security=$archive ;;
        *) exit 100 ;;
    esac
    key=/usr/share/keyrings/ubuntu-archive-keyring.gpg
    [ -s "$key" ] || exit 100
    temp=$(mktemp -d)
    trap 'rm -rf "$temp"' EXIT
    chmod 755 "$temp"
    mkdir -p "$temp/lists/partial"
    # Use APT's configured architecture set (including enabled variants).
    # dpkg --print-architecture is the ABI, not the index target list:
    # Ubuntu 25.10+ can select amd64v3 while dpkg still returns amd64.
    # An explicit arch=amd64 source option overrides those targets and
    # can incorrectly propose downgrading the installed variant packages.
    for suite in "$VERSION_CODENAME" "$VERSION_CODENAME-updates" "$VERSION_CODENAME-backports"; do
        printf 'deb [signed-by=%s] %s %s main restricted universe multiverse\n' "$key" "$archive" "$suite"
    done > "$temp/ubuntu.list"
    printf 'deb [signed-by=%s] %s %s-security main restricted universe multiverse\n' "$key" "$security" "$VERSION_CODENAME" >> "$temp/ubuntu.list"
    echo "APT_OFFICIAL_MIRROR_FALLBACK: $VERSION_CODENAME/$arch"
    apt_official() {
        apt-get -o Dir::Etc::sourcelist="$temp/ubuntu.list" -o Dir::Etc::sourceparts=- \
            -o Dir::State::lists="$temp/lists" -o Acquire::Retries=2 \
            -o Acquire::http::Timeout=20 -o Acquire::https::Timeout=20 \
            -o APT::Get::Allow-Downgrades=false -o APT::Install-Recommends="$apt_recommends" "$@"
    }
    # Run the bounded network phase under timeout without changing shell policy.
    timeout -k 10s 120s apt-get -o Dir::Etc::sourcelist="$temp/ubuntu.list" -o Dir::Etc::sourceparts=- \
        -o Dir::State::lists="$temp/lists" -o Acquire::Retries=2 -o Acquire::https::Timeout=20 \
        update -o APT::Update::Error-Mode=any || { echo "APT_OFFICIAL_INDEX_FAILED: INFRASTRUCTURE_FAILURE" >&2; exit 100; }
    timeout -k 10s 120s apt-get -o Dir::Etc::sourcelist="$temp/ubuntu.list" -o Dir::Etc::sourceparts=- \
        -o Dir::State::lists="$temp/lists" -o Acquire::Retries=2 -o Acquire::https::Timeout=20 \
        -o APT::Get::Allow-Downgrades=false -o APT::Keep-Downloaded-Packages=true -o APT::Install-Recommends="$apt_recommends" \
        --download-only install -y "$@" || { echo "APT_OFFICIAL_DOWNLOAD_FAILED: INFRASTRUCTURE_FAILURE" >&2; exit 100; }
    apt_official --no-download install -y "$@" || { rc=$?; echo "APT_CONFIGURATION_FAILED: exit=$rc" >&2; exit "$rc"; }
)

install_apt_packages() {
    [ "$#" -gt 0 ] || { echo "No APT package names supplied" >&2; return 2; }
    for package in "$@"; do
        case "$package" in
            -*|*[!a-z0-9+.-]*|'') echo "Invalid APT package name: $package" >&2; return 2 ;;
        esac
    done
    if apt_packages_installed "$@"; then
        echo "APT_ALREADY_INSTALLED: no network access needed"
    else
        export DEBIAN_FRONTEND=noninteractive
        attempt=1
        while :; do
            if timeout -k 10s 120s apt-get -o Acquire::Retries=2 -o Acquire::http::Timeout=20 -o Acquire::https::Timeout=20 update -o APT::Update::Error-Mode=any &&
               timeout -k 10s 120s apt-get -o Acquire::Retries=2 -o Acquire::http::Timeout=20 -o Acquire::https::Timeout=20 -o APT::Get::Allow-Downgrades=false -o APT::Keep-Downloaded-Packages=true -o APT::Install-Recommends="$apt_recommends" --download-only install -y "$@"; then
                break
            fi
            if [ "$attempt" -ge 2 ]; then
                echo "APT_DOWNLOAD_FAILED: regional retry budget exhausted" >&2
                ubuntu_official_fallback "$@" || { rc=$?; echo "APT_RECOVERY_FAILED: exit=$rc" >&2; return "$rc"; }
                # The fallback completes installation using its own signed indexes.
                apt_packages_installed "$@" || { echo "APT_INSTALL_VERIFICATION_FAILED" >&2; return 1; }
                dpkg-query -W -f='${Package}\t${Version}\n' "$@"
                return 0
            fi
            echo "APT_DOWNLOAD_RETRY: refreshing signed indexes" >&2
            sleep 5
            attempt=$((attempt + 1))
        done
        # Do not retry maintainer scripts or hide package configuration errors.
        apt-get -o APT::Get::Allow-Downgrades=false -o APT::Install-Recommends="$apt_recommends" --no-download install -y "$@" || { rc=$?; echo "APT_CONFIGURATION_FAILED: exit=$rc" >&2; return "$rc"; }
    fi
    apt_packages_installed "$@" || {
        echo "APT_INSTALL_VERIFICATION_FAILED" >&2
        return 1
    }
    dpkg-query -W -f='${Package}\t${Version}\n' "$@"
}

# Preserve each caller's exact native dependency set.
if [ "${1:-}" = "--apt-packages" ] || [ "${1:-}" = "--apt-packages-no-recommends" ]; then
    if [ "$1" = "--apt-packages-no-recommends" ]; then apt_recommends=false; fi
    shift
    command -v apt-get >/dev/null 2>&1 || { echo "APT unavailable" >&2; exit 2; }
    install_apt_packages "$@"
    exit
fi

# Determine the package manager and install dependencies
if command -v yum >/dev/null 2>&1; then
    echo "Using yum (RHEL/CentOS/manylinux)..."
    # Runner image mirrors can briefly return incomplete repomd.xml files.
    # Retry only with fresh metadata; never skip dependency installation.
    attempt=1
    while ! yum install -y gmp-devel mpfr-devel zlib-devel openssl-devel cmake pkgconfig; do
        if [ "$attempt" -ge 4 ]; then
            echo "Error: yum dependency installation failed after four attempts."
            exit 1
        fi
        yum clean metadata || true
        sleep "$((attempt * 3))"
        attempt=$((attempt + 1))
    done
elif command -v dnf >/dev/null 2>&1; then
    echo "Using dnf (Fedora/AlmaLinux)..."
    attempt=1
    while ! dnf install -y gmp-devel mpfr-devel zlib-devel openssl-devel cmake pkgconf; do
        if [ "$attempt" -ge 4 ]; then
            echo "Error: dnf dependency installation failed after four attempts."
            exit 1
        fi
        dnf clean metadata || true
        sleep "$((attempt * 3))"
        attempt=$((attempt + 1))
    done
elif command -v microdnf >/dev/null 2>&1; then
    echo "Using microdnf (Oracle Linux/minimal images)..."
    microdnf install -y gmp-devel mpfr-devel zlib-devel openssl-devel cmake pkgconfig
elif command -v apk >/dev/null 2>&1; then
    echo "Using apk (Alpine Linux/musllinux)..."
    apk add gmp-dev mpfr-dev zlib-dev openssl-dev cmake pkgconf
elif command -v apt-get >/dev/null 2>&1; then
    echo "Using apt-get (Debian/Ubuntu)..."
    install_apt_packages libgmp-dev libmpfr-dev zlib1g-dev libssl-dev cmake pkg-config
else
    echo "Error: Could not find a supported package manager (yum, dnf, microdnf, apk, apt-get)."
    exit 1
fi

# Some manylinux RPM development packages provide the headers and linker
# symlinks but no pkg-config descriptors. The native MPFR bridge's Rust
# build.rs uses pkg-config to discover them, so create *only missing* site-
# local descriptors after checking the RPM owner and actual system files.
# Do not synthesize a successful probe for missing libraries or override
# an existing descriptor. Debian/Alpine retain their normal package metadata.
if command -v rpm >/dev/null 2>&1; then
    for dep in gmp mpfr; do
        if ! pkg-config --exists "$dep"; then
            if ! rpm -q "${dep}-devel" >/dev/null 2>&1 \
                || [ ! -f "/usr/include/${dep}.h" ] \
                || [ ! -f "/usr/lib64/lib${dep}.so" ]; then
                echo "Error: ${dep} pkg-config metadata and verified RPM headers/libs unavailable."
                exit 1
            fi
            pc_dir=/usr/local/lib/pkgconfig
            mkdir -p "$pc_dir"
            version=$(rpm -q --queryformat '%{VERSION}' "${dep}-devel")
            # Keep the descriptor scoped to the already-installed system RPM.
            # QuPRS quprs/build.rs separately probes GMP and MPFR.
            cat > "$pc_dir/${dep}.pc" <<EOF
prefix=/usr
exec_prefix=\${prefix}
libdir=/usr/lib64
includedir=/usr/include
Name: ${dep}
Description: ${dep} headers and library installed by system RPM
Version: ${version}
Libs: -L\${libdir} -l${dep}
Cflags: -I\${includedir}
EOF
            echo "Created missing RPM metadata: $pc_dir/${dep}.pc"
        fi
        pkg-config --exists "$dep" || {
            echo "Error: ${dep} metadata still unresolved after installation."
            exit 1
        }
        pkg-config --libs --cflags "$dep"
    done
fi

echo "Successfully installed all system dependencies."