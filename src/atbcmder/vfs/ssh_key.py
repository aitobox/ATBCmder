"""Tell before connecting whether an SSH private key needs a passphrase from the user."""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def needs_passphrase(path: str) -> bool:
    """True if the private key in *path* is encrypted and the SSH agent does not hold it.

    A file that cannot be read or is no key gives False: a passphrase would not help, and
    connecting reports what is wrong with it.
    """
    import paramiko

    # The same attempts as paramiko makes when it logs in.
    for key_class in (paramiko.RSAKey, paramiko.ECDSAKey, paramiko.Ed25519Key):
        try:
            key_class.from_private_key_file(path)
            return False
        except paramiko.PasswordRequiredException:
            return not _agent_holds(path)
        except Exception as exc:  # paramiko leaks many error types for files that are no key
            logger.debug("%s is no %s: %s", path, key_class.__name__, exc)
    return False


def _agent_holds(path: str) -> bool:
    """True if the SSH agent can log in with the key in *path*, going by its ``.pub`` file."""
    import paramiko
    from paramiko.pkey import PublicBlob

    try:
        public_key = PublicBlob.from_file(f"{path}.pub").key_blob
        agent = paramiko.Agent()
        try:
            return any(key.asbytes() == public_key for key in agent.get_keys())
        finally:
            agent.close()
    except (OSError, ValueError, paramiko.SSHException) as exc:
        logger.debug("Could not look for %s in the SSH agent: %s", path, exc)
        return False
