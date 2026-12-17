"""Open a copied LUKS2 fixture read-only for the deployed-image rollback rehearsal."""
from contextlib import contextmanager, ExitStack
from pathlib import Path
import secrets
import subprocess

from qualification import command, directory


@contextmanager
def recovered_backup(work, snapshot):
    # The caller allocated a fresh, private, root-owned temporary directory.
    private = work / "original.luks"
    replica = work / "replica.luks"
    mount = work / "encrypted"
    folder = mount / "snapshot"
    name = work.name + "-backup"
    device = Path("/dev/mapper") / name
    password = secrets.token_bytes(48)

    def crypt(*args):
        subprocess.run(["sudo", "cryptsetup", *args, "--key-file", "-"], input=password,
                       check=True, timeout=120)

    @contextmanager
    def mounted(bundle, *, initialize=False):
        with ExitStack() as cleanup:
            options = [] if initialize else ["--readonly"]
            crypt("open", "--type", "luks", *options, bundle, name)
            cleanup.callback(command, "sudo", "cryptsetup", "close", name)
            if initialize:
                command("sudo", "mkfs.ext4", "-q", device)
            flags = "nodev,nosuid,noexec" if initialize else "ro,noload,nodev,nosuid,noexec"
            command("sudo", "mount", "-o", flags, device, mount)
            cleanup.callback(command, "sudo", "umount", mount)
            yield

    command("sudo", "mkdir", "-m", "0700", mount)
    command("sudo", "fallocate", "-l", "96M", private)
    crypt("luksFormat", "--batch-mode", "--type", "luks2", private)
    with mounted(private, initialize=True):
        directory(folder)
        digest = snapshot("create", volume=folder)
        snapshot("verify", digest, volume=folder)
    witness = command("sudo", "sha256sum", private).stdout.split()[0]
    command("sudo", "cp", "--reflink=never", private, replica)
    assert command("sudo", "sha256sum", replica).stdout.split()[0] == witness
    with mounted(replica):
        snapshot("verify", digest, volume=folder)
        yield folder, digest
