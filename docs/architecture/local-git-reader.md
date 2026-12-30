# Local Git reader

[Issue #39](https://github.com/pressje04/rootcause/issues/39) supplies a synchronous
implementation of the [RepositoryReader port](../../src/rootcause/application/ports.py).
The adapter lives in [local_git](../../src/rootcause/adapters/local_git/).
It performs no checkout, diff, test execution, investigation integration or remote access.

## Registration and authority

Only trusted composition supplies the executable, limits and registrations.

```python
from rootcause.adapters.local_git import (
    GitReadLimits,
    LocalGitRepositoryReader,
    LocalRepositoryRegistration,
)

reader = LocalGitRepositoryReader(
    (
        LocalRepositoryRegistration(
            repository_id, approved_root, frozenset(approved_ids)
        ),
    ),
    git_executable=trusted_git,
    limits=GitReadLimits(),
)
```

Use an approved absolute executable and a canonical absolute local directory.
On macOS supply the trusted physical platform prefix (for example
`/private/tmp` instead of the `/tmp` alias). Never resolve an untrusted repository
symlink to manufacture approval. The operator establishes the original logical
ID, location and revision policy. An object ID, branch name or successful lookup
cannot grant permission. Requests contain no filesystem roots.

Construction rejects invalid policy, duplicate IDs or stores, unsupported layouts
and unavailable Git capabilities with a configuration error. The reader copies
commit sets and checks device and inode identities of every root component,
the Git directory and the object store on each operation. Replacement or relocation
requires re-registration. Replace and retire old readers to change policy.
Existing readers do not receive revocations.

An explicit ID is checked against that repository's allowlist before lookup.
Named selectors use bounded reference metadata, object type and size, and
annotated tag bodies to identify the final commit. Authorization precedes
retrieval of any commit body, tree or blob. Every pinned method independently
checks eligibility and local commit type. Parent IDs disclose the recorded
edges of the authorized commit, without granting permission to read parents.
A missing parent object does not erase an edge. A root requires a complete valid
commit with no parent records.

## Supported profile

- Controlled local Linux or macOS host with POSIX process groups, selectable
  pipes, SHA-1 digest support and an operator-trusted native Git installation.
  Supply a direct binary that runs without diagnostics in the isolated environment.
- Ordinary non-bare repositories with an in-place `.git` directory, conventional
  files backend, repository format 0, SHA-1 loose objects and standard local
  packs. The storage admission check enumerates the object store on each call.
  Only regular single-link storage files in recognised locations are admitted.
- A narrow configuration screen accepts conventional core, user, branch,
  remote, diff, filter, credential, gc, maintenance and init sections with
  simple assignments. Includes, continuations, unknown sections, worktree
  overrides, promisor settings and extensions are outside the profile.
  Git never receives this configuration. Some otherwise valid repositories
  will require a separately prepared supported copy.
- No linked worktrees, external object alternates, partial or shallow stores,
  grafts, symlinked locations, reftable, SHA-256 or unusual pack layouts.
  Loose replacement namespaces are rejected. Packed replacement refs remain
  outside the private namespace and cannot replace objects.
- Full commit IDs, detached HEAD, a single HEAD link to a supported branch,
  exact loose or packed heads and tags, and unambiguous short names.
  Loose entries have precedence. Short branch/tag collisions fail even for
  identical targets. Packed records must have unique valid names and respect
  declared sorting. At most one peeled ID may immediately follow each record.
  Only named tags peel. Packed peeled hints grant no authority.
  Arbitrary symbolic chains and revision expressions are unsupported.
- Raw tree directory mode `40000` and regular file modes `100644` and `100755`.
  Listings validate the complete tree namespace, including directories, sort by
  exact domain path spelling and reject symlinks, gitlinks and unrepresentable
  names. Listing success says nothing about availability of file blobs.
  Source lookup traverses exact UTF-8 components. An unrelated symlink does not
  prevent access to a regular sibling. A ranged reference is a caller error.
  No decoding, normalization, filtering or line ending changes apply to content.

## Git and process boundary

The only command forms are the following, with the executable and private
directory supplied by trusted code.

```text
<git> --no-pager --no-replace-objects --git-dir=<private>
      -c core.hooksPath=<private>/hooks -c core.fsmonitor=false
      -c gc.auto=0 -c maintenance.auto=false -c protocol.allow=never
      cat-file (--batch-check | --batch)
```

Registration probes both exact forms against an empty private store with a
missing-object query. Read operations send only canonical SHA-1 IDs followed by
LF. A private temporary Git directory outside the registered root supplies HEAD,
empty refs, empty hooks and the working directory. Only the validated object
store is exposed through GIT_OBJECT_DIRECTORY. No registered index, working tree,
config or executable is selected by Git. The private directory is removed on exit.

The child receives a fresh environment with private HOME and XDG configuration,
C locale, fixed system PATH, system and global Git configuration disabled,
no inherited credentials, Git variables or tracing, no replacement objects,
optional locks, prompts or allowed transports. Lazy fetching is disabled where
supported. Exclusion of promisor stores and remote configuration plus denial
of Git protocols are independent controls. No shell, text conversion, hooks,
external diff, network commands or repository writes are required.

## Limits and cleanup

[GitReadLimits](../../src/rootcause/adapters/local_git/registration.py) provides
configurable engineering defaults. Each field accepts positive values up to
four times its default. Only durations admit fractional values.

| Scope | Default |
|---|---|
| Reader operation / open child lifetime | 10 s / 5 s |
| Processes / batch object queries | 4 / 10,000 |
| Aggregate stdout / stderr | 16 MiB / 64 KiB |
| Blob / commit or tag / individual tree | 1 MiB / 256 KiB / 4 MiB |
| Files / visited entries including parent edges | 25,000 / 50,000 |
| Path bytes including directory prefixes / depth | 4 MiB / 128 |
| Tag / symbolic link budgets | 8 / 8, with only one symbolic HEAD hop supported |
| Packed refs / single loose reference / config | 2 MiB / 4 KiB / 256 KiB |
| Administrative inspection units / metadata bytes | 100,000 / 4 MiB |
| Termination grace and final reap wait | 250 ms each per child |

Administrative units count inspected paths, directory entries and metadata
records. Admission has a separate budget per registration. The executable probe
uses its own default budget. Each read shares a monotonic deadline across
filesystem checks, selection, both batch channels and traversal. An open
channel shortens that deadline to its own expiry. Streams are acquired in
bounded chunks with a one-byte overflow check. Object sizes, exact framing,
types, IDs and content digests are checked. Unexpected diagnostics, missing
terminators, extra bytes and unsuccessful exits prevent success.

On interruption or exhaustion, stop querying, terminate the dedicated process
group, escalate to forced termination, close pipes and bound the reap wait.
An exited leader can leave descendants in the group. After reaping, the
reader checks for PID reuse before each group signal and skips an uncertain
identity. This POSIX check is not atomic with signaling. Descendants that
leave the group are outside this control.
Cleanup may extend elapsed time beyond the acquisition deadline. An existing
operational failure or caller interruption takes precedence over cleanup
errors and deadline expiry during cleanup. Provisional observations still
require successful process finalization. A finalization failure takes
precedence over a subsequent cleanup error. Cleanup failure alone produces
an I/O failure. Failed
operations do not expose partial listings or content.

## Outcomes and limitations

Use the existing [application outcomes and validators](../../src/rootcause/application/repository.py).
Missing registered roots, absent revisions and absent tree paths identify their
own resources. Unknown repositories, policy denial and identity changes are
inaccessible. Unsupported layouts, selectors, entry types or paths are
unsupported. Operational failures distinguish timeout, resource limit, invalid
response and I/O error. Missing objects referenced by a validated tree are
inconsistent observations. Public outcomes carry logical targets and fixed
reasons, without raw diagnostics or host paths.

The operator must control the executable, local filesystem, temporary location
and registration lifetime. Administrative data and object storage must remain
stable during each read. Ref movement between calls is supported. No atomic
multi-ref snapshot or protection against hostile concurrent writers, mount
changes, inode reuse or native Git defects is claimed. Directory checks cannot
eliminate races. Deadlines are cooperative around filesystem calls, process
creation and parsing. A blocked kernel call may exceed its deadline.
Adapter limits bound acquired data and work, without imposing kernel memory,
CPU, disk, PID or network quotas. Git can allocate memory during decompression.
Use separately enforced host controls where those guarantees are required.
This component is unsuitable as a general sandbox for arbitrary repositories.

## Verification scope

The unit, contract and integration tests for this adapter contribute partial
evidence for FR-003/V-FR-003, FR-005/V-FR-005, NFR-002/V-NFR-002,
NFR-003/V-NFR-003, NFR-006/V-NFR-006, NFR-007/V-NFR-007 and
NFR-010/V-NFR-010. Full investigation acquisition, execution, replay,
cancellation and deployment controls remain separate verification work.

## Comparison inventory

[Revision comparison](revision-comparison.md) adds two read operations.
`read_inventory` shares the complete listing traversal and retains opaque
content identities and regular/executable modes. `read_inventory_source`
checks the observed path identity against the expected one and applies
the smaller of the caller's remaining allowance and the adapter limit.
Both use the same pinned authorization, command forms and cleanup as above.
