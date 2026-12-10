---
title: "Bootc: My Fedora Workstation Is a Container Image Now"
date: 2026-11-14
description: What bootc containers are, why an immutable core keeps a workstation predictable, how the image, Flatpak and Nix layers stay flexible - and how updates now stage themselves in the background.
tags: [Linux, Fedora, bootc, Immutable, Containers, Nix]
image: /images/blog/2026/bootc-layers-hero.webp
imageAlt: "Realistic cartoon home office at dusk — a man in a plaid shirt leans back at his desk beside a retro computer whose tower is a stack of translucent labeled blocks: $HOME + /etc on top, then /nix, /var, and a glowing foundation block /usr — the atomic image etched with a penguin; a small robot helper beside the keyboard holds a freshly printed green checkmark label"
---

My workstation runs Fedora, but the operating system on it is a container image I build myself: a plain `Containerfile`, a weekly CI job, and a signed image in a registry that the machine boots from. The whole thing lives in [github.com/dverdonschot/fedora-gnome-bootc-ewt](https://github.com/dverdonschot/fedora-gnome-bootc-ewt) - this post is the tour: what bootc is, why an immutable core suits a workstation, what is still rough for people who are not comfortable in a terminal, and how the setup splits into a core that updates itself plus a Nix layer for everything that moves faster.

### A few words on the vocabulary

If the terms below are new to you, these are the short versions (the hands-on post has the full table with links):

| Term | What it means |
|---|---|
| ostree-native container | Fedora's way of putting an immutable system inside a container image: `/usr` comes from the image, everything mutable lives elsewhere |
| rpm-ostree | the client-side tool on Fedora Atomic that stages image updates, keeps rollbacks and merges config |
| rebase | switching a machine to a different image - or a newer build of the same one - and rebooting into it |

## What a bootc container actually is

A bootc image is an ordinary container image that happens to contain a whole operating system: kernel, systemd, desktop, the lot. You build it with `buildah` or Podman, push it to a registry, and the machine boots *that image* - not a mixture of the image plus whatever was installed on top later.

**The system is one artifact.** `/usr` arrives as a single unit from the registry, so there is no "I installed this package last March" state to reconcile. An upgrade means: pull the next image, stage it, boot into it.

**Configuration and data live outside the artifact.** `/etc` is merged at boot (your edits survive), `/var` is seeded once on first install, and `$HOME` is yours. The image can be thrown away and replaced without touching what you care about.

**The build pipeline is the container pipeline.** Nothing about building an operating system is special any more: a `Containerfile`, a CI job, a registry, a signature. Caching, digests and keyless signing all apply to the OS, because it *is* a container.

## Why an immutable core suits a workstation

Immutability buys a property that is hard to get otherwise: **the system is exactly what was built, every time.** There is nowhere for drift to hide - a change means a new image, and a new image means a commit to a `Containerfile` that shows up in a `git diff`. My own Tailscale install made this concrete: it used to be layered on by hand, which both drifts and blocks clean updates, so it moved *into* the image. Now it arrives with every build.

Updates also stop being a gradual mutation and become a swap. The previous deployment stays on disk, so a bad update is one reboot away from being undone - no package database surgery, no wondering which of forty updates broke something. And because CI builds the image from a clean checkout every week, an install from a USB stick reproduces the same system I run, months later.

## Modularity: swap one layer, keep the rest

Immutability sounds rigid, and it is - for the part you *want* to be rigid. The flexibility comes from splitting the machine into layers that update independently:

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

Each row has its own cadence: the kernel and system daemons change slowly and must change together, GUI apps move fast in `/var`, and version-sensitive developer tools live in `/nix`. A change in one row never forces a reboot of the others.

Variants are cheap because the "system" is just a `Containerfile` plus a few overlay files: a different desktop, a kiosk setup or a gaming machine is mostly one `FROM` line and one package block, and machine-specific bits - kernel arguments, service defaults - are declarative files in the repo rather than commands someone has to remember.

## Updates now stage themselves

Two automatic pieces meet in the middle:

**The image publishes itself.** CI rebuilds every Monday (05:30 my time), pulls the latest Fedora base, and pushes a fresh signed image to `ghcr.io`.

**The machine stages itself.** The image ships `AutomaticUpdatePolicy=stage` plus an enabled `rpm-ostreed-automatic.timer`: about an hour after boot, and then once a day while the machine is on, rpm-ostree downloads and unpacks the next deployment in the background. What it does *not* do is reboot me - the new deployment simply boots at the next power-on. For a workstation that is only on for a few hours a day, that is the right shape: every day it is used, that day's update is ready for the next time you turn it on.

You can watch it work with `rpm-ostree status`, which shows the staged deployment waiting. Flatpaks and the Nix toolchain are deliberately outside this loop - they update with `flatpak update` and `nix profile upgrade`, no reboot involved. Prefer to trigger it yourself? `bootc upgrade` pulls and stages on your command - see the [hands-on post](/blog/2026-12-10-bootc-hands-on-build-your-own-image.html) for the update commands and rollout details.

## What is still missing before normal users can use this

Based on what I hit myself:

- **Installing still feels like a text adventure.** A fresh install is `bootc install to-disk` with a device path; adopting an existing Fedora Atomic install is the two-step dance of rebasing to the unsigned image first and then the signed one. Both are terminal-only.
- **Kernel arguments do not follow a rebase.** Install-time kargs from the image apply at `bootc install` only; on the rebase path they have to be applied once by hand - exactly the kind of detail a normal user should never see.
- **`/var` seeding surprises people.** Flatpaks are only seeded on first install and never refreshed by upgrades, so I ship a manifest and a small installer script instead of baking them in.
- **No easy offline story.** A custom image is large and there is no cheap official way to hand someone an ISO of it.

## My setup: fedora-gnome-bootc-ewt

One `Containerfile` builds the image from Fedora's GNOME base, ends with `bootc container lint`, and is published by CI with keyless cosign signing - so the machine can verify with `ostree-image-signed:` and no keys need copying around. Packages are installed with `dnf5` rather than `rpm-ostree install`, which does not work inside container builds.

I will not repeat the build recipe here - the [companion post](/blog/2026-12-10-bootc-hands-on-build-your-own-image.html) is the step-by-step: installing the image, building your own Containerfile (including the lint quirks and the kernel-argument drop-ins), switching between desktops, and where Flatpak, Homebrew and Nix fit in. What belongs on *this* page is the picture of how the pieces stack:

![Diagram of the bootc setup: the Containerfile built from the Fedora base image, rebuilt and signed weekly by CI, published to ghcr.io, with the workstation below showing /usr as the atomic image and /etc, /var and /nix as the mutable layers on top](/images/blog/2026/bootc-layers.svg)

## The flexible layer: nix/apps.nix

One piece of the stack deserves its own paragraph: the image ships Fedora's `nix` packages, but the Nix store lives outside the image - so anything installed there survives rebases and never bloats the artifact. My user toolchain is declared in [`nix/apps.nix`](https://github.com/dverdonschot/fedora-gnome-bootc-ewt/blob/main/nix/apps.nix); to be precise about a word I have been sloppy with, **this is not a flake**, it is a plain Nix expression pinning nixpkgs to a known revision. The companion post covers the commands and where Flatpak, Homebrew and Nix each fit.

That is the shape of it: a small core that rebuilds and stages itself, with the fast-moving pieces stacked on top, each following its own update path.

## Where this is heading

The missing pieces are known and mostly upstream: a friendlier install flow, kernel arguments that survive a rebase, and a story for getting a custom image onto a USB stick. Until then the shape stays the one I would recommend today - a small immutable core that updates itself in the background, and whatever changes fast stacked above it.
