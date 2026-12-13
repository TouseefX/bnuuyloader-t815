# The rescue, ported to T815 — what transfers and what does not

Read this before building anything. Two of upstream's constants do not transfer,
and one piece of advice I gave earlier was wrong.

## 1. What the rescue actually is

Not a "second loader". It is a **small 32-bit system living in BOOT** (and RECOVERY)
whose only job is to look at PARAM and, when the loader's part is not one it knows,
write back the one that is. Its materials:

| file | meaning |
|---|---|
| `param.img.gz` | the PARAM image holding the known-good loader |
| `loader.sha256` | SHA-256 of that image's first *extent* bytes |
| `stock.sha256` | SHA-256 of the stock PARAM's first *extent* bytes |
| `extent` | how many bytes of PARAM belong to the loader |
| `also.sha256` | other loaders it must leave alone |

It writes nothing unless every one of those checks out and the write reads back.

## 2. The extent does not transfer

Upstream: `LOADER_BYTES = 7340032 = 0x700000` (7 MiB of an 8 MiB PARAM).

Your dump:

```
param.bin           1,157,120 bytes  (1.104 MiB)
tar ends at         0x118200  (1,147,392 bytes)
trailing region     9,728 zero bytes
```

**`0x700000` is past the end of the data you actually have.** Not past the end of
the partition — `p8` is 16,384 sectors = 8 MiB — but past the end of the *image*.
Everything from `0x11A800` to `0x700000` is on your tablet and in no file you have
given me.

So a T815 rescue cannot be built on upstream's extent. Three candidates, and the
choice is not mine to make:

| extent | bytes | sha256 (of a stock T815 dump) | problem |
|---|---|---|---|
| `0x118200` — tar end | 1,147,392 | `e918da98…2bf15` | excludes the trailing 9,728 bytes |
| `0x11A800` — image size | 1,157,120 | `08ea2598…53d28` | may include S-Boot's env |
| `0x700000` — upstream | 7,340,032 | not computable | 6,183,168 bytes unknown |

### Why this is dangerous, not academic

Upstream learned this the hard way: *"S-Boot rewrites the end of PARAM whenever it
boots a kernel itself."* If any of that rewritten region falls inside the extent,
the hash changes on every fallback boot — and the rescue then sees a loader it does
not know, rewrites it, and **restarts in a loop that looks exactly like a loader
that never works.**

The 9,728 trailing bytes are the suspicious part. A tar ends at `0x118200`, and
`0x118200 + 9728 = 0x11A800`. That is too neat to be a coincidence: it may be
precisely where S-Boot keeps its environment. If it is, `0x11A800` is the wrong
extent and `0x118200` is the right one.

**I cannot settle this from the files I have.** It needs a real PARAM dump, taken
twice across a reboot, and diffed.

## 3. I gave you wrong advice. Here is the correction

I said the rescue converts "one shot into many". **It does not**, for the case that
matters to you. Upstream's own table separates two failures:

| failure | S-Boot then | recoverable by the rescue? |
|---|---|---|
| the logo holds **no loader code** — it never fires | boots BOOT normally | **yes** — rescue runs, rewrites PARAM |
| the logo holds code that **runs and hangs** | nothing hands back | **no** — stuck |

A loader with an uncalibrated block is the **second** kind: it runs, and hangs.
The rescue lives in BOOT, and BOOT is only reached when something hands back. So
the rescue does not protect you from the failure your loader is most likely to have.

The only thing that recovers a hang is download mode and the stock PARAM.

That does not make the rescue pointless — it heals PARAM after S-Boot rewrites its
environment, and it recovers a non-firing logo. But it is not the insurance policy I
described, and I should not have called it one.

## 4. What T815 needs, in order

1. **Make the loader not hang.** That is the engine model in `TRACES.md`, and it is
   the only real protection. Nothing else substitutes for it.
2. **A full PARAM dump, twice across a reboot**, to settle the extent. Requires root
   to read `mmcblk0p8`, which you do not have.
3. **`t815/rescue.py`** — the extent checker below, once the extent is known.
4. **The rescue image itself** — a 32-bit kernel + initramfs packed into `boot.img`.
   Built on a PC. You have no PC.

Note what is *not* on the list: writing BOOT now. Your BOOT holds stock Android. It
is your fallback for the hand-back case and it works. Leave it alone until a rescue
image exists to replace it.

## 5. What is checkable today

`t815/rescue.py` computes the identification hash for every candidate extent and
refuses to pick one. Run it against a dump to see whether a dump is self-consistent:

```sh
python3 t815/rescue.py --param PARAM-dump.bin --extent 0x118200
python3 t815/rescue.py --identify --param PARAM-dump.bin
```

`--identify` reports which candidate extents are computable from the dump and which
are not, which is how you tell a full 8 MiB dump from the 1.1 MiB firmware image.

## 6. The honest summary

The rescue is portable in *design* and not in *constants*. Building it for T815 needs
a boot image we cannot compile here, an extent that needs a root dump we cannot take,
and a PC to write it. It is not the next step.

**The next step is still the engine model** — because that is what stops the hang,
and the hang is the thing no rescue in BOOT can fix.
