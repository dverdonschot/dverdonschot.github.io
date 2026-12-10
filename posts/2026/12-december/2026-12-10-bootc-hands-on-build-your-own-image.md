---
title: "Bootc Hands-On: Build Your Own Fedora Image and Switch Desktops Like a Layer"
date: 2026-12-10
description: A hands-on bootc guide. Where rpm-ostree came from and what bootc fixes, installing a custom image, switching desktops with a rebase, building your own Fedora image in a Containerfile, and where Flatpak, Homebrew, Nix and Toolbox fit in.
tags: [Linux, Fedora, bootc, Immutable, Containers, Flatpak, Nix]
image: /images/blog/2026/bootc-hands-on-hero-user.webp
imageAlt: Realistic cartoon workshop — a man lifts a retro desktop computer out of a cardboard crate while a robot and an excited child watch; conveyor belts behind carry cardboard boxes with penguin stamps, wall signs pointing GNOME 45 and COSMIC, a pegboard of tools and a desk with keyboards and code-filled monitors
---

My Fedora workstation runs an operating system that is a container image I build myself: a plain `Containerfile`, a weekly CI build, a signed image the machine boots from, and a small immutable core with everything fast-moving stacked on top in layers. That one sentence is the philosophy. This post is the workshop manual — the actual commands: how to get onto a bootc system, why it beats package-by-package upgrades, how to build your own image, and how I switch between GNOME and COSMIC the way you would swap a layer.

### The vocabulary, short version

| Term | What it means |
|---|---|
| [bootc](https://bootc.dev/bootc/) | tooling and conventions for shipping a whole Linux system as a regular container image, and booting exactly that image |
| [Containerfile](https://docs.podman.io/en/latest/markdown/podman-build.1.html) | the recipe that builds a container image (what Docker calls a `Dockerfile`) |
| Fedora Silverblue | Fedora Workstation's immutable sibling: GNOME on rpm-ostree, the desktop Fedora's own bootc base images build on |
| rpm-ostree | the client-side tool on Fedora Atomic desktops that deploys whole-filesystem images, keeps the previous one for rollback and stages updates in the background |
| rebase | pointing the machine at a different image (or a newer build of the same one) and rebooting into it |
| [cosign](https://docs.sigstore.dev/cosign/keyless/) | signs container images so a machine can verify the image really came from my CI |

## A short history of rpm-ostree

rpm-ostree has been building immutable Linux desktops since before "immutable" was a marketing term. The project grew out of [OSTree](https://ostreedev.github.io/ostree/) — "git for operating system binaries" — which stores a filesystem tree the way git stores source: content-addressed, deduplicated, every version intact. Fedora put RPM packages inside that model and shipped it as [Project Atomic](https://www.projectatomic.io/) around 2014, which evolved into today's [Fedora Atomic Desktops](https://fedoraproject.org/atomic-desktops/): Silverblue for GNOME, Kinoite for KDE, Sway Atomic, and friends.

That solved the big problem package-by-package upgrades never could: the system changes as a whole, and the previous deployment stays bootable on disk for rollback.

**What rpm-ostree never quite solved is the delivery problem.** A traditional distro update happens on your machine, at update time, against your machine's state — a client-side computation. rpm-ostree is sophisticated about exactly that (it can layer packages, override the kernel, blend configurations), but the flip side is that your system is a one-off result computed locally, and the tooling has to understand the entire RPM ecosystem on your machine to do it safely.

[bootc](https://bootc.dev/bootc/) moves that computation somewhere else: to CI. The system stops being an image assembled on your machine and becomes an image someone *built and shipped*. Since a container image already contains an `/usr` — and OSTree storage, checksums, and deployment were all in place — the pieces click together into an ostree-native container. The image is built with ordinary container tooling, pushed to an ordinary registry, and the client side shrinks to pulling, verifying and deploying it; rpm-ostree's local-assembly machinery fades away. Fedora ships the [quay.io/fedora-ostree-desktops](https://quay.io/organization/fedora-ostree-desktops) bases, and the container ecosystem does the rest.

The problems that resolve to, concretely:

- **Reproducibility** — the exact system I run is the artifact my CI built; no per-machine package state to reconstruct. A change means a new image, and a new image means a commit to a `Containerfile` that shows up in a `git diff` — nowhere for drift to hide.
- **Delivery pipeline** — caching, digests and signing: the well-trodden container path, now applied to the OS.
- **One artifact per tier** — an "image" can be a personal desktop, a kiosk, or a fleet's baseline; variants are mostly one `FROM` line and one package block. Switching between them is an operation you will see below.
- **Rollback for free** — the system changes as a whole and the previous deployment stays bootable on disk; a bad update is one reboot away from being undone, no package database surgery.

## Installing a bootc image

There are two ways onto a bootc system: install the image straight to a disk, or adopt an existing Fedora Atomic install. Both come from a terminal, and this is still the roughest edge of the whole story.

Why go through it at all? Because the system becomes exactly what was built, every time. My own Tailscale install made this concrete: it used to be layered on by hand, which both drifts and blocks clean updates, so it moved *into* the image. Now it arrives with every build.

The clean path — this wipes the target disk:

```bash
sudo bootc install to-disk --filesystem=xfs \
  ostree-unverified-registry:ghcr.io/dverdonschot/fedora-gnome-bootc-ewt:45 /dev/sdX
```

To adopt an existing Silverblue/Kinoite machine, rebase it onto your image:

```bash
sudo rpm-ostree rebase \
  ostree-unverified-registry:ghcr.io/dverdonschot/fedora-gnome-bootc-ewt:45
sudo systemctl reboot
```

`-unverified-` is the honest name: nothing has checked this image yet. Once you have signed images (below), verify and rebase again with the signed reference:

```bash
sudo rpm-ostree rebase \
  ostree-image-signed:docker://ghcr.io/dverdonschot/fedora-gnome-bootc-ewt:45
```

Two one-time details worth knowing before the first boot. First, `/var` — where Flatpaks live — is only seeded on first install and is never updated by upgrades, so GUI applications need their own step; my image ships [build/install-flatpaks.sh](https://github.com/dverdonschot/fedora-gnome-bootc-ewt/blob/main/build/install-flatpaks.sh) for exactly that. Second, kernel arguments applied via the image's install config only take effect on `bootc install` to disk; on the rebase path they carry over from your current deployment, so anything custom (`rpm-ostree kargs --append=...`) is a one-time manual command.

## Switching images — and switching your desktop

This is the mental shift: **the desktop is part of the image, so switching desktops is switching images, not installing packages.** A rebase stages the new deployment next to the current one; nothing on disk is touched until you reboot, and the old deployment stays bootable. If the alternative desktop turns out not to be for you, the previous image is one reboot away — `rpm-ostree rollback` even switches the default boot entry without rebooting.

I run two images off the same package list: [`fedora-gnome-bootc-ewt`](https://github.com/dverdonschot/fedora-gnome-bootc-ewt) (bootc, from the `quay.io/fedora-ostree-desktops/silverblue` base) and [`fedora-cosmic-atomic-ewt`](https://github.com/dverdonschot/fedora-cosmic-atomic-ewt) (BlueBuild-style, built from Fedora's COSMIC Atomic base). Switching between them is one command:

```bash
# GNOME (my bootc image)
sudo rpm-ostree rebase \
  ostree-image-signed:docker://ghcr.io/dverdonschot/fedora-gnome-bootc-ewt:45
sudo systemctl reboot

# COSMIC (the BlueBuild sibling)
sudo rpm-ostree rebase \
  ostree-image-signed:docker://ghcr.io/dverdonschot/fedora-cosmic-atomic-ewt:latest
sudo systemctl reboot
```

Two practical notes. Flatpaks are desktop-agnostic — they come with you across the rebase. And check what you are on before you rebase: `rpm-ostree status` shows the current deployment, the staged one if any, and which image each came from.

## Building your own image

The whole system is a `Containerfile`. The real one lives in [my repo](https://github.com/dverdonschot/fedora-gnome-bootc-ewt/blob/main/Containerfile); the pattern, stripped to its bones:

```dockerfile
FROM quay.io/fedora-ostree-desktops/silverblue:45

RUN --mount=type=cache,dst=/var/cache \
    --mount=type=cache,dst=/var/log \
    dnf5 -y install tailscale virt-manager; \
    dnf5 -y remove firefox

# systemd unit defaults, the supported way to flip presets in an image:
COPY files/system/usr/lib/systemd/system-preset/80-automatic-updates.preset \
     /usr/lib/systemd/system-preset/

# install-time kernel arguments (applied by `bootc install`):
COPY files/bootc/install/00-my-kargs.toml /usr/lib/bootc/install/

# the final commit makes the image an ostree-native one:
RUN ostree container commit
```

A few things that are not obvious, all learned the messy way:

- **`dnf5`, not `rpm-ostree install`** — `rpm-ostree install` is a client-side command for booted systems and does not work in a build; `dnf5` has shipped on Atomic Desktops since Fedora 41 and is the supported build-time tool.
- **One big `RUN` beats many small ones** for layer hygiene — dnf5's cache and log mounts keep the layer clean.
- **`/usr/local` is a symlink to `/var/usrlocal`** on Atomic Desktops. COPY scripts into it one file at a time; a recursive COPY of a directory will hurt you.
- **Do not add `--mount=type=tmpfs,dst=/tmp`** — the base image's `/tmp` is exactly what `dnf5` needs, and a rootless-buildah tmpfs breaks it with a cryptic `mkstemp` permission error.
- **Flatpaks are deliberately not baked in** — `/var` is only seeded on first install, so a manifest (`build/flatpak-list.txt`) plus an idempotent installer script wins over baking.
- **Lint it: `bootc container lint`** at the end of the build catches the class of mistakes above while they are still cheap.

Then push it and point a machine at it:

```bash
podman build -t ghcr.io/YOURUSER/fedora-gnome:45 .
podman push ghcr.io/YOURUSER/fedora-gnome:45
```

For anything you use daily, put a CI job behind it. Mine (`.github/workflows/build.yml`) rebuilds every Monday morning, pulling whatever the Fedora base image has become in the meantime — that is how *my* machine tracks upstream Fedora without me doing anything. It pushes and [keyless-signs](https://docs.sigstore.dev/cosign/keyless/) with cosign, so machines verify with `ostree-image-signed:` and no keys are ever copied around. Signing sounds like paranoia for a personal image; it costs one workflow step and it is what makes every rebase machine-checked.

## Updating

The system splits into layers that update independently — immutability sounds rigid, and it is, for the part you *want* to be rigid:

```text
┌──────────────────────────────────────────────────────┐
│  $HOME + /etc      your data and config, always yours│
├──────────────────────────────────────────────────────┤
│  /nix              CLI/dev toolchain, updates with   │
│                    `nix profile upgrade`, no reboot  │
├──────────────────────────────────────────────────────┤
│  /var              Flatpaks (GUI apps), updates with │
│                    `flatpak update`, no reboot       │
├──────────────────────────────────────────────────────┤
│  /usr              the atomic image: kernel, desktop,│
│                    daemons. Replaced as a whole.     │
└──────────────────────────────────────────────────────┘
```

The system has two clocks, and they run independently:

**The image updates itself.** CI rebuilds weekly and pushes a new signed image to the registry. On the machine, the image sets `AutomaticUpdatePolicy=stage` and enables `rpm-ostreed-automatic.timer`: the machine checks the registry periodically in the background, and when a newer image exists it downloads, unpacks and *stages* it — the next boot entry is already prepared. Nothing reboots on its own; the staged deployment simply wins the next power-on. `rpm-ostree status` shows it sitting there waiting.

Prefer to stay in control? `bootc upgrade` (or `rpm-ostree upgrade`) does the same pull-and-stage on your command.

**Your layered stuff updates itself, too, on different rhythm:**

```bash
flatpak update        # GUI apps, whenever you like — no reboot
nix profile upgrade   # CLI/dev toolchain, no reboot
brew upgrade          # Homebrew packages, no reboot
```

And when an update breaks something: the previous deployment is still on disk. Reboot into it, or pin the current one permanently with `rpm-ostree rollback` — no package surgery, no guessing which of forty updates did it.

## The rough edges

Being honest about what is still missing, for people who are not comfortable in a terminal:

- **Installing still feels like a text adventure.** Both paths above are terminal-only, and the two-step unsigned→signed dance is unexplainable to a newcomer.
- **Kernel arguments do not follow a rebase.** Install-time kargs apply at `bootc install` only; on the rebase path they must be applied once by hand.
- **`/var` seeding surprises people.** Flatpaks arrive only on first install and are never refreshed by upgrades.
- **No easy offline story.** A custom image is large, and there is no cheap official way to hand someone an ISO of it.

None of these are bootc-specific dead ends — they are known, mostly upstream, and shrinking with every release. Until they land, the shape stays the one I would recommend today: a small immutable core that updates itself in the background, and whatever changes fast stacked above it.

## Installing extra packages — pick the right layer

Here is the part that decides whether immutable Linux is pleasant or miserable: **match the tool to the correct layer.** Reaching for one hammer produces either a bloated image (everything in the Containerfile) or a drifting system (everything layered on ad hoc).

| Want | Use | Reboot? |
|---|---|---|
| GUI app | [Flatpak](https://flatpak.org/) (`flatpak install`) | no |
| CLI/dev tools, fast-moving | Nix, [Homebrew](https://brew.sh/), or toolbox | no |
| System daemons, kernel modules, drivers | into the image (`dnf5` in the `Containerfile`) | next boot |
| Full mutable sandbox with host access | [Toolbox](https://containertoolbox.org/) / [Distrobox](https://distrobox.it/) container | no |
| One-off try-out of a CLI tool | `nix shell` / `nix run` | no |

A GUI app belongs in Flatpak — sandboxed, desktop-integrated, and it updates without touching the OS. **Homebrew on Linux**: install once with the official script and `brew install` works famously; it does not touch the immutable `/usr`, keeps its own prefix under `/home/linuxbrew`, and shines for CLI tools that move faster than Fedora releases. Nix does the same job with a different philosophy — every package version coexists in `/nix/store`, so rollbacks and `nix shell` one-offs are trivial; the image ships Fedora's `nix` and `nix-daemon`, the store lives outside the image, and my user toolchain is declared in [`nix/apps.nix`](https://github.com/dverdonschot/fedora-gnome-bootc-ewt/blob/main/nix/apps.nix). Toolbox for when you genuinely want a throwaway mutable environment (compilers for one project, a quick `dnf install` experiment) with your home directory mounted inside.

What belongs *in the image*: anything behind systemd (daemons, services), anything touching the kernel or GPU, anything you want present on every machine that boots the image. On my images, Tailscale, libvirt, the podman-docker shim, ollama. The rule of thumb from the previous post still holds: system integration in the image, user-space tools layered on top, GUI apps in Flatpak.

There is one escape hatch to know about but treat as a debt: `rpm-ostree install <package>` layers a package onto the *deployed* system, immediately and without CI — but it is invisible in the Containerfile and vanishes on the next rebase to a different image. Fine for `rpm-ostree install --apply-live htop` to test something today; move it into the image or Nix before it becomes load-bearing.

## Wrapping up

The mental model in one breath: the operating system is a container image, versioned and delivered exactly like the software you deploy at work. Different desktops are different images you rebase between; updates are staged images waiting for the next reboot; and everything fast-moving lives on layers above, each with its own package manager and none of them requiring a reboot.

If you want to see a concrete image end to end: [fedora-gnome-bootc-ewt](https://github.com/dverdonschot/fedora-gnome-bootc-ewt) (bootc/GNOME) and its COSMIC sibling [fedora-cosmic-atomic-ewt](https://github.com/dverdonschot/fedora-cosmic-atomic-ewt) — both are a Containerfile you can fork and make your own. The layers diagram above is the whole philosophy in one picture: a small core that rebuilds and stages itself, with the fast-moving pieces stacked on top, each following its own update path.
