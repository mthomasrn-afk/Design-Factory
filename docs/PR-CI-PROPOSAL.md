# Pull-request CI safety boundary

The modern workflow runs on pushes to main, pull requests, and manual dispatch. It uses GitHub-hosted Ubuntu 24.04, pinned checkout and upload actions, pinned upstream package digests, a read-only contents token, no persisted checkout credentials, no secrets or service accounts, no self-hosted runners, and no privileged pull_request_target trigger. Synthetic fixtures only; fixed job and worker bounds and seven-day artifact retention.

Pull-request source and artifacts are untrusted. A maintainer reviews changes to workflows and test code before approving execution or merge. A green test is not a security audit or physical engineering acceptance. Do not add real designs, private evidence, credentials or private infrastructure to CI. The maintainer configures main protection and required checks separately after verifying the actual check identity.
