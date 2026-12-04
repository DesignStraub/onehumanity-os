"""Zustandsverzeichnis: ~/.local/state/onehumanity-os/

  workspaces/*.json   gespeicherte Arbeitsräume
  favoriten.json      Favoriten

migrate() verschiebt Zustandsdateien aus dem alten Verzeichnis (Arbeitstitel
"Raster-OS": /var/lib/raster/workspaces) einmalig ins neue. Bereits vorhandene
Dateien im neuen Verzeichnis werden nie überschrieben.
"""
import errno
import logging
import os

log = logging.getLogger(__name__)


def ensure_dir(path):
    os.makedirs(path, mode=0o700, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def migrate(old_dir, new_dir):
    """Gibt die Liste der verschobenen Dateinamen zurück."""
    if not old_dir or not os.path.isdir(old_dir) or os.path.islink(old_dir):
        return []
    ensure_dir(new_dir)
    moved = []
    for name in sorted(os.listdir(old_dir)):
        src = os.path.join(old_dir, name)
        dst = os.path.join(new_dir, name)
        if not name.endswith(".json") or os.path.islink(src) or not os.path.isfile(src):
            continue
        if os.path.exists(dst):
            log.warning("Migration: %s existiert schon im neuen Verzeichnis, alte Datei bleibt liegen", name)
            continue
        try:
            os.replace(src, dst)
        except OSError as e:
            # Verschiedene Mounts (auch systemd-Bind-Mounts mit gleichem st_dev): kopieren, dann löschen.
            if e.errno != errno.EXDEV:
                raise
            _copy_move(src, dst)
        os.chmod(dst, 0o600)
        moved.append(name)
    try:
        os.rmdir(old_dir)
    except OSError:
        pass
    if moved:
        log.info("Migration: %d Datei(en) von %s nach %s verschoben", len(moved), old_dir, new_dir)
    return moved


def _copy_move(src, dst):
    with open(src, "rb") as f:
        data = f.read()
    fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.unlink(src)
