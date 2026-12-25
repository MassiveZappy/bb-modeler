# Factory jobs and GPU coordination

Keep the job database and GPU lock on one local LNX filesystem. Point every
factory worker to the same queue root. `JobQueue.submit(key, kind, payload)`
is idempotent for a given key and specification. Use a stable job key for
artifact publication as well. A worker claims a CPU or GPU job, renews its
lease while active, and records one successful result or a failed attempt.

The queue preserves pending and running states, uses exponential retry
delays, and stops retrying after the configured attempt limit. A new claim
recovers expired attempts. Stale workers cannot heartbeat or publish
a result after expiry. Application workers should resume existing asset
artifacts by their job ID when an attempt ends after writing them.

Use each claim as a context manager. GPU claims additionally hold an
OS-owned exclusive lock. A missed heartbeat cannot overlap two live GPU
holders. If a worker starts the GPU task in a child process, pass
`lease.pass_fds` to the child so the lock remains held until that GPU work
ends. Run manually scheduled training or inference under the same lock
when factory GPU workers are active.
