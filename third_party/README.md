# Third-party source staging

Third-party repositories are not copied here yet. Candidate projects and review requirements are tracked in [the integration registry](../docs/OPEN_SOURCE_INTEGRATION_REGISTRY.md).

Before importing source, pin an immutable upstream commit, review its license and notices, inspect dependencies/security, and determine whether an adapter or submodule is safer than vendoring. Never execute imported code in the primary NEEL workspace.
