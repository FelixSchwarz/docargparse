export UV_MALWARE_CHECK := "1"
export UV_BUILD_CONSTRAINT := justfile_directory() / "build-constraints.txt"
export UV_REQUIRE_BUILD_HASHES := "1"
export UV_PREVIEW_FEATURES := "build-dependency-hashes,malware-check"

# uv ignores "uv.lock" for isolated builds, so the build tools are pinned separately.
[doc('update "uv.lock" and "build-constraints.txt" to the latest versions and install them')]
update-dependencies:
    uv lock --upgrade
    uv export --quiet --locked --only-group=build --no-header --no-annotate --output-file=build-constraints.txt
    uv sync --locked

# update pinned hook repositories in "prek.toml"
update-prek-hooks:
    uv run --locked prek update --freeze --cooldown-days=7

# Stays within the current major version unless "--allow-major-upgrades" is used.
[doc('pin GitHub Actions in ".github/workflows" to the latest commit sha')]
update-workflow-actions *ARGS:
    ./tools/update-workflow-actions.py --cooldown-days=7 {{ARGS}}

[doc('run all "update-..." recipes')]
update-all-pinned-dependencies: update-dependencies update-prek-hooks update-workflow-actions
