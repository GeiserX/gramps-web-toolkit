"""Offline restore rehearsal primitives. A caller must supply the isolated adapter."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import time
import uuid
from contextlib import ExitStack


class Hold(Exception):
    """Conditions for continuing have not been established."""


class Unknown(Hold):
    """A request may have landed. Do not retry."""


def need(ok, reason):
    if not ok:
        raise Hold(reason)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


PHASES = ('bootstrap-admin', 'create-tree', 'bootstrap-owner', 'owner-login', 'identity-readback',
          'restore-dryrun', 'restore-apply', 'snapshot-before', 'operation-test', 'restore-recovery', 'snapshot-after')


class Journal:
    """One new, private directory per rehearsal. Receipts contain fixed fields only."""

    def __init__(self, root):
        self.root = Path(root)
        need(stat.S_ISDIR(self.root.lstat().st_mode), 'JOURNAL_ROOT')

    def write(self, phase, data):
        result = phase.endswith('-result')
        need(phase.removesuffix('-result') in PHASES, 'PHASE_FIXED')
        receipt = {'state': 'VERIFIED' if result else 'INTENT', 'at': data.get('at')}
        if result:
            receipt['validationCompleted'] = True
        need(type(receipt['at']) in (float, int) and data == receipt, 'JOURNAL_FIELDS')
        payload = canonical(receipt)
        need(len(payload) <= 8192, 'JOURNAL_BOUND')
        directory = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            try:
                fd = os.open(phase + '.json', flags, 0o600, dir_fd=directory)
            except FileExistsError:
                raise Hold('PRIOR_INTENT_NO_RETRY') from None
            with os.fdopen(fd, 'wb') as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            os.fsync(directory)
        finally:
            os.close(directory)

    def exists(self, phase):
        need(phase.removesuffix('-result') in PHASES, 'PHASE_FIXED')
        return (self.root / (phase + '.json')).exists()


class Once:
    def __init__(self, journal, fault_phase=None):
        need(fault_phase is None or fault_phase in PHASES, 'FAULT_FIXED')
        self.j = journal
        self.fault = fault_phase

    def call(self, phase, invoke, validate):
        need(phase in PHASES, 'PHASE_FIXED')
        need(not self.j.exists(phase), 'PRIOR_INTENT_NO_RETRY')
        self.j.write(phase, {'state': 'INTENT', 'at': time.time()})
        try:
            result = invoke()
        except BaseException:
            raise Unknown('REQUEST_FAILED_OR_ACK_UNKNOWN') from None
        if self.fault == phase:
            raise Unknown('INJECTED_LOST_ACK_NO_RETRY')
        try:
            need(validate(result) is not False, 'VALIDATION_FAILED')
        except BaseException:
            raise Unknown('UNVERIFIED_RESPONSE_NO_RETRY') from None
        try:
            self.j.write(phase + '-result', {'state': 'VERIFIED', 'at': time.time(), 'validationCompleted': True})
        except BaseException:  # the request landed, but its receipt did not: the intent still blocks a replay
            raise Unknown('RESULT_RECEIPT_UNWRITTEN_NO_RETRY') from None
        return result


def require_clone_identity(original, expected, observed):
    for value in (original, expected, observed):
        try:
            need(isinstance(value, str) and str(uuid.UUID(value)) == value, 'UUID_FORMAT')
        except ValueError:
            raise Hold('UUID_FORMAT') from None
    need(original != expected and observed == expected, 'CLONE_IDENTITY_MISMATCH')
    return {'treeIdentityVerified': True, 'distinctFromOriginal': True}


def graph_summary(snapshot):
    """Digest complete, normalized namespace -> handle -> object maps supplied by the adapter."""
    need(type(snapshot) is dict and snapshot, 'GRAPH_SHAPE')
    result = {}
    for ns, objects in snapshot.items():
        need(ns in ('people', 'families', 'events', 'places', 'sources', 'citations',
                    'repositories', 'media', 'notes', 'tags'), 'GRAPH_NAMESPACE')
        need(type(objects) is dict, 'GRAPH_MAP')
        need(all(type(h) is str and h and type(v) is dict for h, v in objects.items()), 'GRAPH_HANDLES')
        result[ns] = {'count': len(objects), 'handleSetSHA256': digest(sorted(objects)), 'objectsSHA256': digest(objects)}
    return result


def compare_graph(before, after):
    a, b = graph_summary(before), graph_summary(after)
    need(set(a) == set(b), 'GRAPH_NAMESPACE_CHANGE')
    changes = [ns for ns in a if a[ns] != b[ns]]
    return {'match': not changes, 'changedNamespaces': changes, 'before': a, 'after': b}


def _verify_file(directory, rel, row):
    # Open each component relative to the already-open parent. Do not follow
    # links between a separate path check and the read.
    with ExitStack() as files:
        for part in rel.parts[:-1]:
            directory = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            files.callback(os.close, directory)
        fd = os.open(rel.name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=directory)
        files.callback(os.close, fd)
        st = os.fstat(fd)
        need(stat.S_ISREG(st.st_mode) and type(row['bytes']) is int and st.st_size == row['bytes'], 'MEDIA_SIZE_TYPE')
        h = hashlib.sha256()
        while block := os.read(fd, 1024 * 1024):
            h.update(block)
        need(h.hexdigest() == row['sha256'], 'MEDIA_DIGEST')
        end = os.stat(rel.name, dir_fd=directory, follow_symlinks=False)
        need(os.path.samestat(st, end) and end.st_size == st.st_size and end.st_mtime_ns == st.st_mtime_ns,
             'MEDIA_CHANGED_DURING_READ')
        return st.st_size


def media_verify(root, manifest):
    """Check a private inventory. Report no file paths, even on missing or unreadable media."""
    root = Path(root)
    need(isinstance(manifest, list), 'MEDIA_MANIFEST')
    seen, total = set(), 0
    try:
        need(root.resolve() == root and root.is_dir(), 'MEDIA_ROOT')
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for row in manifest:
                need(isinstance(row, dict) and set(row) == {'relative', 'bytes', 'sha256'}, 'MEDIA_ROW')
                name = row['relative']
                need(isinstance(name, str) and '\0' not in name, 'MEDIA_PATH')
                try:
                    name.encode('utf-8')  # a name the OS decoded with surrogates has no canonical digest
                except UnicodeEncodeError:
                    raise Hold('MEDIA_PATH') from None
                rel = PurePosixPath(name)
                need(not rel.is_absolute() and rel.parts and '..' not in rel.parts and str(rel) == name, 'MEDIA_PATH')
                need(name not in seen, 'MEDIA_DUPLICATE')
                seen.add(name)
                total += _verify_file(directory, rel, row)
        finally:
            os.close(directory)
    except (OSError, RuntimeError):
        raise Hold('MEDIA_UNREADABLE') from None
    return {'entries': len(seen), 'logicalBytes': total, 'manifestSHA256': digest(manifest), 'allVerified': True}


def _confirmed(result):
    need(result is True, 'NOT_CONFIRMED')


class Runner:
    """The adapter retains credentials and must independently attest isolation and authority."""

    def __init__(self, adapter, once, original_uuid):
        self.a = adapter
        self.once = once
        self.original = original_uuid
        self.tree = None
        self.owner_verified = False
        self.applied = False

    def bootstrap(self):
        need(self.a.attest_isolation_and_authority() is True, 'LIVE_ATTESTATION_REQUIRED')
        self.once.call('bootstrap-admin', self.a.native_add_clone_admin, _confirmed)
        tree = self.once.call('create-tree', self.a.native_create_tree,
                              lambda t: require_clone_identity(self.original, t, t))
        self.once.call('bootstrap-owner', lambda: self.a.native_add_clone_owner(tree), _confirmed)
        self.once.call('owner-login', lambda: self.a.native_owner_login(tree), _confirmed)
        self.once.call('identity-readback', self.a.native_owner_tree_readback,
                       lambda observed: require_clone_identity(self.original, tree, observed))
        self.tree = tree
        self.owner_verified = True
        return tree

    def _native_restore_guarded(self, dryrun, recovery=False):
        # Recheck after the durable intent, immediately before every invocation.
        need(self.owner_verified and self.tree is not None, 'OWNER_IDENTITY_NOT_VERIFIED')
        need(self.a.attest_isolation_and_authority() is True, 'LIVE_ATTESTATION_REQUIRED')
        require_clone_identity(self.original, self.tree, self.a.native_owner_tree_readback())
        need(not recovery or self.applied, 'NO_VERIFIED_APPLY')
        return self.a.native_restore(dryrun)

    def _validate_restore(self, result):
        summary = self.a.validate_restore_summary(result)
        need(isinstance(summary, dict) and summary.get('valid') is True, 'RESTORE_NOT_VERIFIED')

    def restore(self, recovery=False):
        need(self.owner_verified and self.tree is not None, 'OWNER_IDENTITY_NOT_VERIFIED')
        if recovery:
            return self.once.call('restore-recovery', lambda: self._native_restore_guarded(False, recovery=True),
                                  self._validate_restore)
        self.once.call('restore-dryrun', lambda: self._native_restore_guarded(True), self._validate_restore)
        result = self.once.call('restore-apply', lambda: self._native_restore_guarded(False), self._validate_restore)
        self.applied = True
        return result
