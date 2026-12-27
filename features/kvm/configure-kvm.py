"""Prepare the container's login groups before any desktop services start."""
import grp
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess


def mount_points():
    # Bind mounts can share st_dev with the image. Decode mountinfo's octal escapes.
    with open("/proc/self/mountinfo", encoding="utf-8", errors="surrogateescape") as stream:
        return {re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), line.split()[4])
                for line in stream}


def image_entries(directory, mounts):
    with os.scandir(directory) as entries:
        for entry in entries:
            if entry.path in mounts:
                continue
            info = entry.stat(follow_symlinks=False)
            yield entry.path, info
            if stat.S_ISDIR(info.st_mode):
                yield from image_entries(entry.path, mounts)


def move_group(group, mounts):
    used = {g.gr_gid for g in grp.getgrall()} | {p.pw_gid for p in pwd.getpwall()}
    owned = []
    for path, info in image_entries("/", mounts):
        used.add(info.st_gid)
        if info.st_gid == group.gr_gid:
            if stat.S_ISREG(info.st_mode) and (
                info.st_mode & (stat.S_ISUID | stat.S_ISGID) or "security.capability" in os.listxattr(path)
            ):
                raise SystemExit(f"Refusing to change privileged file {path}")
            owned.append(path)
    replacement = next((gid for gid in range(999, 99, -1) if gid not in used), None)
    if replacement is None:
        raise SystemExit("No free system GID for KVM group migration")
    # groupmod also updates primary GIDs in /etc/passwd. Never follow a link into a volume.
    subprocess.run(["groupmod", "-g", str(replacement), group.gr_name], check=True)
    for path in owned:
        os.chown(path, -1, replacement, follow_symlinks=False)


def main():
    device = os.stat("/dev/kvm")
    gid = device.st_gid
    if not stat.S_ISCHR(device.st_mode) or not gid or device.st_mode & 0o060 != 0o060:
        raise SystemExit("Expected /dev/kvm with a non-root group and group read/write access")
    user = pwd.getpwuid(int(os.environ["SUDO_UID"]))
    configure_group(user, gid)


def configure_group(user, gid):
    mounts = mount_points()
    if any(p == "/etc" or p.startswith("/etc/") and Path(p).name in
           {"group", "gshadow", "passwd", "shadow"} for p in mounts):
        raise SystemExit("Cannot modify mounted account databases")
    groups = [g for g in grp.getgrall() if g.gr_gid == gid]
    name = f"hostkvm-{gid}"
    if len(groups) > 1:
        raise SystemExit(f"Ambiguous KVM GID {gid}")
    if groups and groups[0].gr_name in ("kvm", name):
        name = groups[0].gr_name
    else:
        if groups:
            if not 100 <= gid < 1000 or gid == user.pw_gid:
                raise SystemExit(f"Refusing to move non-system or reserved group {groups[0].gr_name}")
            move_group(groups[0], mounts)
        subprocess.run(["groupadd", "-g", str(gid), name], check=True)
    if gid not in os.getgrouplist(user.pw_name, user.pw_gid):
        subprocess.run(["usermod", "-aG", name, user.pw_name], check=True)


if __name__ == "__main__":
    main()
