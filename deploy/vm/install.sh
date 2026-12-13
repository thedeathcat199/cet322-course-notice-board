#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
install_root=/opt/course-notice-board
config_root=/etc/course-notice-board
credentials="$config_root/mongo-credentials.env"
nginx_site=course-notice-board

if ! sudo test -f "$credentials" && [[ ! -f "$root/.env" ]]; then
    printf '%s\n' 'Bring the project .env to the VM before installing.' >&2
    exit 1
fi

sudo apt-get update
sudo apt-get install -y nginx python3 python3-venv curl gnupg
if ! command -v mongod >/dev/null; then
    . /etc/os-release
    case "${ID:-}:${VERSION_CODENAME:-}" in
        ubuntu:focal|ubuntu:jammy|ubuntu:noble) ;;
        *) printf '%s\n' 'Install MongoDB Community 8.0 for this distribution before running this installer.' >&2; exit 1 ;;
    esac
    keydir="$(mktemp -d)"
    trap 'rm -f -- "$keydir/server.asc" "$keydir/server.gpg"; rmdir -- "$keydir"' EXIT
    curl --fail --silent --show-error --location https://www.mongodb.org/static/pgp/server-8.0.asc -o "$keydir/server.asc"
    gpg --batch --dearmor --output "$keydir/server.gpg" "$keydir/server.asc"
    sudo install -m 0644 "$keydir/server.gpg" /usr/share/keyrings/mongodb-server-8.0.gpg
    printf 'deb [ arch=amd64,arm64 signed-by=/usr/share/keyrings/mongodb-server-8.0.gpg ] https://repo.mongodb.org/apt/ubuntu %s/mongodb-org/8.0 multiverse\n' "$VERSION_CODENAME" |
        sudo tee /etc/apt/sources.list.d/mongodb-org-8.0.list >/dev/null
    sudo apt-get update
    sudo apt-get install -y mongodb-org-server
fi

if ! id noticeboard >/dev/null 2>&1; then
    sudo useradd --system --user-group --no-create-home --shell /usr/sbin/nologin noticeboard
fi
sudo install -d -m 0755 "$install_root"
sudo install -d -m 0750 -o noticeboard -g noticeboard /var/lib/course-notice-board /var/lib/course-notice-board/mongo-data
sudo install -d -m 0750 -o root -g noticeboard "$config_root"
if ! sudo test -f "$credentials"; then
    sudo install -m 0600 "$root/.env" "$credentials"
fi
sudo cp -R "$root/noticeboard" "$install_root/"
sudo python3 -m venv "$install_root/.venv"
sudo "$install_root/.venv/bin/python" -m pip install -r "$root/requirements.txt"

sudo install -m 0644 "$root/deploy/vm/noticeboard-mongo.service" "$root/deploy/vm/noticeboard-web.service" /etc/systemd/system/
sudo install -m 0644 "$root/deploy/vm/nginx.conf" "/etc/nginx/sites-available/$nginx_site"
if ! sudo test -e "/etc/nginx/sites-enabled/$nginx_site"; then
    sudo ln -s "/etc/nginx/sites-available/$nginx_site" "/etc/nginx/sites-enabled/$nginx_site"
fi
sudo nginx -t
sudo systemctl daemon-reload
sudo systemctl enable --now noticeboard-mongo
(
    cd "$install_root"
    sudo "$install_root/.venv/bin/python" -m noticeboard.vm_setup \
        --credentials "$credentials" --web-env "$config_root/web.env" --project-env "$root/.env"
    if sudo test -f /var/lib/course-notice-board/notices.db; then
        sudo "$install_root/.venv/bin/python" -m noticeboard.import_sqlite \
            /var/lib/course-notice-board/notices.db --origin vm --env-file "$credentials"
    fi
)
sudo chown root:noticeboard "$config_root/web.env"
sudo systemctl enable noticeboard-web
sudo systemctl restart noticeboard-web
sudo systemctl enable --now nginx
sudo systemctl reload nginx
curl --fail --silent --show-error --retry 3 --retry-delay 1 --retry-all-errors http://127.0.0.1:8088/readyz
printf '\n'

ip -4 -brief address
printf '%s\n' 'Open http://<VM-IP>:8088 from the host.'
