---
title: "Bootc Hands-On: Build Your Own Fedora Image and Switch Desktops Like a Layer"
date: 2026-12-10
description: A hands-on bootc guide. Build and verify a custom Fedora image in a Containerfile, install it, switch desktops with a rebase, and find where Flatpak, Homebrew, Nix and Toolbx fit in.
tags: [Linux, Fedora, bootc, Immutable, Containers, Flatpak, Nix]
image: /images/blog/2026/bootc-hands-on-hero-user.webp
imageAlt: Realistic cartoon workshop — a man lifts a retro desktop computer out of a cardboard crate while a robot and an excited child watch; conveyor belts behind carry cardboard boxes with penguin stamps, wall signs pointing GNOME 45 and COSMIC, a pegboard of tools and a desk with keyboards and code-filled monitors
---

This is the workshop manual for my bootc setup. The [previous post](/blog/2026-11-14-bootc-fedora-workstation.html) covers the philosophy — why an immutable container image suits a workstation, how the machine splits into layers, and why updates staging themselves in the background is such a good fit for how I actually work. This one is mostly commands: build your own image, verify and install it, and switch between GNOME and COSMIC the way you would swap a layer.

## The vocabulary, short version

| Term | What it means |
|---|---|
| [bootc](https://bootc.dev/bootc/) | tooling and conventions for shipping a whole Linux system as a regular container image, and booting that image |
| [Containerfile](https://docs.podman.io/en/latest/markdown/podman-build.1.html) | the recipe that builds a container image (what Docker calls a `Dockerfile`) |
| Fedora Silverblue | Fedora Workstation's immutable sibling: GNOME on rpm-ostree, and the base for my GNOME image |
| rpm-ostree | the client-side tool on Fedora Atomic desktops that deploys whole-filesystem images, keeps the previous one for rollback and stages updates in the background |
| rebase | pointing the machine at a different image and rebooting into it; fetching a newer build of the current image is an upgrade |
| [cosign](https://docs.sigstore.dev/cosign/signing/overview/) | signs and verifies container images; keyless signatures tie a signature to an OIDC identity instead of a long-lived private key |

## Why the image is built in CI

rpm-ostree grew out of [OSTree](https://ostreedev.github.io/ostree/) — “git for operating system binaries” — and Fedora's [Project Atomic](https://www.projectatomic.io/) work around 2014. OSTree deploys a filesystem tree as a unit and keeps the previous deployment bootable. Today's [Fedora Atomic Desktops](https://fedoraproject.org/atomic-desktops/) still use that model: Silverblue for GNOME, Kinoite for KDE, Sway Atomic, and friends.

The important distinction for this guide is where your customizations are assembled. With rpm-ostree package layering, the client combines Fedora's base with your local packages and composes a new deployment. An unmodified rpm-ostree system already consumes Fedora's prebuilt base. With the custom bootc workflow here, your packages and configuration go into an image built in CI. Fedora ships the [quay.io/fedora-ostree-desktops](https://quay.io/organization/fedora-ostree-desktops) bases; ordinary container tooling builds, caches, signs and delivers the result.

## Before you start

For the build you need Podman and a registry account; the examples use GitHub Container Registry (`ghcr.io`). The rebase examples start from an existing Fedora Atomic installation. A fresh `bootc install to-disk` needs a bootc-enabled environment with access to the target disk.

Take a backup before rebasing a machine you rely on. For a disk install, check the device name with `lsblk` and replace `/dev/sdX` deliberately: **the install command wipes the entire target disk.**

## Building your own image

The whole system starts with a `Containerfile`. This minimal example has no local file dependencies, so you can save it as `Containerfile` and build it as-is:

```dockerfile
FROM quay.io/fedora-ostree-desktops/silverblue:45

RUN --mount=type=cache,dst=/var/cache \
    --mount=type=cache,dst=/var/log \
    dnf5 -y install tailscale virt-manager && \
    dnf5 clean all && \
    ostree container commit

RUN bootc container lint
```

The `ostree container commit` turns the result into an ostree-native image; the lint checks that it is a well-formed bootc image. My full [Containerfile](https://github.com/dverdonschot/fedora-gnome-bootc-ewt/blob/main/Containerfile) adds systemd presets, install-time kernel arguments and other personal packages. Treat those as optional additions once the minimal build works: a `COPY` directive needs the referenced file to exist in your build context.

A few things that are not obvious, all learned the messy way:

- **`dnf5`, not `rpm-ostree install`** — `rpm-ostree install` is a client-side command for booted systems and does not work in this container build; `dnf5` has shipped on Atomic Desktops since Fedora 41 and is the supported build-time tool.
- **Keep the package operation together** — the cache and log mounts keep dnf5's temporary data out of the resulting image layer.
- **`/usr/local` is a symlink to `/var/usrlocal`** on Atomic Desktops. COPY scripts into it one file at a time; a recursive COPY of a directory will hurt you.
- **Do not add `--mount=type=tmpfs,dst=/tmp`** — the base image's `/tmp` is exactly what `dnf5` needs, and a rootless-buildah tmpfs breaks it with a cryptic `mkstemp` permission error.
- **Flatpaks are deliberately not baked in** — `/var` is only seeded on first install, so a manifest (`build/flatpak-list.txt`) plus an idempotent installer script wins over baking.
- **Keep `bootc container lint` at the end** — it catches malformed bootc metadata and filesystem-layout problems while they are still cheap to fix.

Log in, build and push your image:

```bash
podman login ghcr.io
podman build -t ghcr.io/YOURUSER/fedora-gnome:45 .
podman push ghcr.io/YOURUSER/fedora-gnome:45
```

Replace `YOURUSER` in both commands. For anything you use daily, put a CI job behind the image. Mine rebuilds every Monday at 04:30 UTC, pulling whatever the Fedora base image has become in the meantime — that is how *my* machine tracks upstream Fedora without me doing anything.

CI also [keyless-signs](https://docs.sigstore.dev/cosign/signing/overview/) the published digest with cosign. That avoids managing a long-lived private signing key, but signing alone does not tell a client which publisher to trust. I verify my image explicitly, pinning the GitHub OIDC issuer and this repository's workflow identity:

```bash
cosign verify \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  --certificate-identity-regexp '^https://github.com/dverdonschot/fedora-gnome-bootc-ewt/' \
  ghcr.io/dverdonschot/fedora-gnome-bootc-ewt:45
```

For your own image, change the repository expression to match your workflow. If you want rpm-ostree to enforce signatures while pulling, you also need a suitable `/etc/containers/policy.json` and its trust configuration; `ostree-image-signed:` follows that policy. Signing the image is only half of that setup. The [rpm-ostree container documentation](https://coreos.github.io/rpm-ostree/container/) describes the transports and policy lookup.

## Installing a bootc image

There are two ways onto the custom system: install the image straight to a disk, or adopt an existing Fedora Atomic install. Both come from a terminal, and this is still the roughest edge of the whole story.

The examples below use `ostree-unverified-registry:` because my current image does not ship the client-side signature policy described above. The name is literal: rpm-ostree is not enforcing the cosign signature on this transport. Verify the image with cosign first, as shown above.

For a fresh install, run this from your bootc-enabled environment after checking the target device:

```bash
sudo bootc install to-disk --filesystem=xfs \
  ostree-unverified-registry:ghcr.io/dverdonschot/fedora-gnome-bootc-ewt:45 /dev/sdX
```

To adopt an existing Silverblue/Kinoite machine, rebase it onto the image:

```bash
sudo rpm-ostree rebase \
  ostree-unverified-registry:ghcr.io/dverdonschot/fedora-gnome-bootc-ewt:45
sudo systemctl reboot
```

Once you have configured a signature policy for the repository, you can use the signed transport instead:

```bash
sudo rpm-ostree rebase \
  ostree-image-signed:docker://ghcr.io/dverdonschot/fedora-gnome-bootc-ewt:45
```

Two one-time details worth knowing before the first boot. First, `/var` — where Flatpaks live — is only seeded on first install and is never updated by upgrades, so GUI applications need their own step; my image ships [build/install-flatpaks.sh](https://github.com/dverdonschot/fedora-gnome-bootc-ewt/blob/main/build/install-flatpaks.sh) for exactly that. Second, kernel arguments applied via the image's install config only take effect on `bootc install` to disk; on the rebase path they carry over from your current deployment, so anything custom (`rpm-ostree kargs --append=...`) is a one-time manual command.

## Updating and rolling back

This splits in two: the OS image and everything layered on top. The previous post tells the story of how the staged auto-update *feels* day to day; here is the machinery.

**The image.** CI rebuilds weekly and pushes a new signed image to the registry. On my machine, the image sets `AutomaticUpdatePolicy=stage` and enables `rpm-ostreed-automatic.timer`: the machine checks the registry periodically in the background, and when a newer image exists it downloads, unpacks and *stages* it — the next boot entry is already prepared. Nothing reboots on its own; the staged deployment simply wins the next power-on. `rpm-ostree status` shows it sitting there waiting. Prefer to stay in control? `sudo bootc upgrade` (or `sudo rpm-ostree upgrade`) does the same pull-and-stage on your command.

Flatpak and Homebrew have their own update paths:

```bash
flatpak update   # GUI apps, whenever you like — no OS reboot
brew upgrade     # Homebrew packages, no OS reboot
```

My Nix toolchain is declared in `nix/apps.nix` and managed separately from the OS image. That file is a plain Nix expression rather than a flake, so do not assume the flake-oriented `nix profile upgrade` workflow applies to it. Changing the Nix profile does not require an OS reboot.

When an update breaks something, the previous deployment is still on disk. Choose it from the boot menu, or run `sudo rpm-ostree rollback` to make the previous deployment the default for the next boot. One reboot, no package surgery.

## Switching images — and switching your desktop

This is the mental shift: **the desktop is part of the image, so switching desktops is switching images, not installing packages.** A rebase downloads and stages the new deployment next to the current one; the current system keeps running until you reboot, and the old deployment stays bootable. If the alternative desktop turns out not to be for you, the previous image is one reboot away.

I run two images off the same package list: [`fedora-gnome-bootc-ewt`](https://github.com/dverdonschot/fedora-gnome-bootc-ewt) (bootc, from the `quay.io/fedora-ostree-desktops/silverblue` base) and [`fedora-cosmic-atomic-ewt`](https://github.com/dverdonschot/fedora-cosmic-atomic-ewt) (BlueBuild-style, built from Fedora's COSMIC Atomic base). A rebase plus a reboot switches between them:

```bash
# GNOME (my bootc image)
sudo rpm-ostree rebase \
  ostree-unverified-registry:ghcr.io/dverdonschot/fedora-gnome-bootc-ewt:45
sudo systemctl reboot

# COSMIC (the BlueBuild sibling)
sudo rpm-ostree rebase \
  ostree-unverified-registry:ghcr.io/dverdonschot/fedora-cosmic-atomic-ewt:latest
sudo systemctl reboot
```

These examples use the same unverified bootstrap transport as the installation section; verify the image first rather than treating the registry prefix as a security check. With the appropriate client policy installed, use each repository's signed reference instead.

Two practical notes. Flatpaks are desktop-agnostic — they come with you across the rebase. And check what you are on before you rebase: `rpm-ostree status` shows the current deployment, the staged one if any, and which image each came from.

## Installing extra packages — pick the right layer

Here is the part that decides whether immutable Linux is pleasant or miserable: **match the tool to the correct layer.** Reaching for one hammer produces either a bloated image (everything in the Containerfile) or a drifting system (everything layered on ad hoc).

| Want | Use | Reboot? |
|---|---|---|
| GUI app | [Flatpak](https://flatpak.org/) (`flatpak install`) | no |
| CLI/dev tools, fast-moving | Nix, [Homebrew](https://brew.sh/), or Toolbx | no |
| System daemons, kernel modules, drivers | into the image (`dnf5` in the `Containerfile`) | next boot |
| Full mutable sandbox with host access | [Toolbx](https://containertoolbx.org/) / [Distrobox](https://distrobox.it/) container | no |
| One-off try-out of a CLI tool | `nix shell` / `nix run` | no |

A GUI app belongs in Flatpak — sandboxed, desktop-integrated, and it updates without touching the OS. **Homebrew on Linux**: install once with the official script and `brew install` works well; it does not touch the immutable `/usr`, keeps its own prefix under `/home/linuxbrew`, and shines for CLI tools that move faster than Fedora releases. Nix does the same job with a different philosophy — every package version coexists in `/nix/store`, so rollbacks and `nix shell` one-offs are straightforward; the image ships Fedora's `nix` and `nix-daemon`, the store lives outside the image, and my user toolchain is declared in [`nix/apps.nix`](https://github.com/dverdonschot/fedora-gnome-bootc-ewt/blob/main/nix/apps.nix). Use Toolbx when you genuinely want a throwaway mutable environment (compilers for one project, a quick `dnf install` experiment) with your home directory mounted inside.

What belongs *in the image*: anything behind systemd (daemons, services), anything touching the kernel or GPU, anything you want present on every machine that boots the image. On my images, Tailscale, libvirt, the podman-docker shim, ollama. The rule of thumb from the previous post still holds: system integration in the image, user-space tools layered on top, GUI apps in Flatpak.

There is one escape hatch to know about but treat as a debt: `rpm-ostree install <package>` layers a package onto the *deployed* system, immediately and without CI — but it is invisible in the Containerfile and vanishes on the next rebase to a different image. Fine for `sudo rpm-ostree install --apply-live htop` to test something today; move it into the image or Nix before it becomes load-bearing.

## Wrapping up

Every operation in this post comes back to one move: point the machine at an OCI artifact and reboot. Install is `bootc install to-disk`, switching desktop is a rebase, rolling back is booting the previous deployment, updating is the next image staging itself. Learn that one move and everything else on this page is configuration around it.

If you want to see concrete images end to end: [fedora-gnome-bootc-ewt](https://github.com/dverdonschot/fedora-gnome-bootc-ewt) uses a Containerfile, while its COSMIC sibling [fedora-cosmic-atomic-ewt](https://github.com/dverdonschot/fedora-cosmic-atomic-ewt) uses BlueBuild recipes. Both repositories can be forked and made your own. And when you want the reasoning behind all of it — why an immutable core suits a workstation and what the pieces stack into — [the previous post](/blog/2026-11-14-bootc-fedora-workstation.html) has that covered.
