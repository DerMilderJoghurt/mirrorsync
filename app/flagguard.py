"""Zusatz-Optionen und Pfade pruefen (seit 1.62.5).

rclone, rsync und restic haben Optionen, die Befehle starten oder beliebige Dateien lesen und schreiben (z. B. ein
Passwort-Befehl oder ein eigenes SSH-Programm). Das darf nur, wer das Recht jobs.scripts hat. Alle anderen koennen die
Optionen aus den Listen unten eintragen. Bewusst eine Liste des Erlaubten: neue Optionen der Programme sind damit
zunaechst gesperrt statt offen."""
import re
import shlex

# Optionen ohne Wert / mit Wert. Nichts aufnehmen, das einen Befehl, eine Datei oder ein Ziel als Wert bekommt.
_RCLONE_BOOL = """
ignore-errors fast-list size-only ignore-existing update no-update-modtime use-server-modtime links no-update-dir-modtime
no-traverse no-check-dest inplace create-empty-src-dirs ignore-case ignore-case-sync ignore-size ignore-times ignore-checksum
checksum immutable existing ignore-existing delete-before delete-during delete-after delete-excluded track-renames metadata
no-unicode-normalization use-mmap no-gzip-encoding disable-http2 server-side-across-configs check-first copy-links skip-links
one-file-system stats-one-line stats-one-line-date progress verbose quiet fix-case refresh-times error-on-no-transfer
human-readable use-json-log
local-no-check-updated local-no-set-modtime local-no-sparse local-no-preallocate local-case-sensitive local-case-insensitive
local-unicode-normalization
sftp-disable-hashcheck sftp-set-modtime sftp-skip-links sftp-disable-concurrent-reads sftp-disable-concurrent-writes
sftp-use-fstat sftp-copy-is-hardlink smb-hide-special-share smb-case-insensitive
s3-no-check-bucket s3-no-head s3-no-head-object s3-disable-checksum s3-force-path-style
drive-use-trash drive-skip-gdocs drive-skip-shortcuts drive-acknowledge-abuse drive-stop-on-upload-limit
onedrive-no-versions ftp-disable-epsv ftp-disable-mlsd ftp-disable-tls13 ftp-force-list-hidden
"""
_RCLONE_VAL = """
timeout contimeout low-level-retries retries retries-sleep multi-thread-streams multi-thread-cutoff multi-thread-chunk-size
multi-thread-write-buffer-size transfers checkers bwlimit bwlimit-file max-age min-age max-size min-size max-depth max-delete
max-delete-size max-transfer max-duration max-backlog cutoff-mode tpslimit tpslimit-burst buffer-size order-by modify-window
partial-suffix track-renames-strategy streaming-upload-cutoff stats stats-log-level stats-file-name-length stats-unit log-level
log-format user-agent expect-continue-timeout exclude include filter exclude-if-present kv-lock-time disable
sftp-chunk-size sftp-concurrency sftp-connections sftp-idle-timeout smb-idle-timeout
webdav-pacer-min-sleep webdav-nextcloud-chunk-size
s3-chunk-size s3-upload-concurrency s3-upload-cutoff s3-copy-cutoff s3-max-upload-parts s3-list-chunk
drive-chunk-size drive-upload-cutoff drive-pacer-min-sleep drive-pacer-burst
onedrive-chunk-size dropbox-chunk-size dropbox-batch-mode dropbox-batch-size dropbox-batch-timeout
b2-chunk-size b2-upload-cutoff b2-upload-concurrency ftp-concurrency ftp-idle-timeout ftp-close-timeout ftp-shut-timeout
"""
_RSYNC_BOOL = """
archive recursive hard-links acls xattrs sparse numeric-ids partial compress checksum size-only ignore-times whole-file
no-whole-file omit-dir-times omit-link-times copy-links copy-dirlinks keep-dirlinks copy-unsafe-links links safe-links
one-file-system inplace fuzzy delete delete-before delete-during delete-delay delete-after delete-excluded force
ignore-errors human-readable stats perms owner group times atimes crtimes no-perms no-owner no-group no-times no-links
no-devices no-specials devices specials executability preallocate delay-updates update existing ignore-existing progress
verbose quiet itemize-changes prune-empty-dirs ignore-missing-args no-implied-dirs cvs-exclude
"""
_RSYNC_VAL = """
bwlimit timeout contimeout compress-level compress-choice checksum-choice max-size min-size modify-window max-delete
exclude include info chmod block-size max-alloc
"""
_RESTIC_BOOL = """
exclude-caches one-file-system ignore-inode ignore-ctime no-scan skip-if-unchanged with-atime no-cache no-extra-verify force
verbose quiet cleanup-cache
"""
_RESTIC_VAL = """
compression exclude iexclude exclude-if-present exclude-larger-than limit-upload limit-download pack-size read-concurrency
retry-lock tag
"""
ALLOWED = {
    "rclone": (frozenset(_RCLONE_BOOL.split()), frozenset(_RCLONE_VAL.split()), "vPluMc"),
    "rsync": (frozenset(_RSYNC_BOOL.split()), frozenset(_RSYNC_VAL.split()), "arHAXSxzcuvhWlLptgoDOJUNymqiIEk"),
    "restic": (frozenset(_RESTIC_BOOL.split()), frozenset(_RESTIC_VAL.split()), "xvq"),
}
DUMP_OK = {"headers", "filters"}   # „--dump auth“ und „bodies“ schrieben Zugangsdaten ins Log


def blocked(program, text):
    """Erste Option, die das Recht jobs.scripts braucht, sonst ''. Wirft ValueError bei offenen Anfuehrungszeichen."""
    flags, values, short = ALLOWED[program]
    toks = shlex.split(text or "")
    i = 0
    while i < len(toks):
        tok = toks[i]
        i += 1
        if not tok:
            continue
        if re.fullmatch(r"-[A-Za-z]+", tok) and all(c in short for c in tok[1:]):
            continue
        name, eq, val = tok[2:].partition("=") if tok.startswith("--") else ("", "", "")
        if name in flags:
            continue
        if name in values or (program == "rclone" and name == "dump"):
            if not eq:
                if i >= len(toks):
                    return tok
                val = toks[i]
                i += 1
            if name == "dump" and not set(val.split(",")) <= DUMP_OK:
                return "--dump " + val
            continue
        return tok.split("=", 1)[0][:60]
    return ""


def snapshot_path(path):
    """Pfad in einem Snapshot: immer absolut. Sonst laese restic einen Pfad, der mit „-“ beginnt, als Option."""
    path = str(path or "")
    return path if path.startswith("/") and "\x00" not in path else None
