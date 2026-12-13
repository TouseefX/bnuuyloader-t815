# Allocation traces: the calibration target

`tools/alloc_trace.py` runs S-Boot's real allocator and real decoder under
Unicorn and records what the decoder asks for. This is the measurement the
forged-block calibration needs: the sequence a forged image has to perturb.

Every trace below was produced with the real `malloc_core` behaviour (16-byte
alignment, `0x10`-byte header per chunk) and the real `jpeg_parse`
(`0x23E146DC`) executing. Only the allocator's free-list is approximated as a
monotonic bump, which is enough to answer *what is requested, in what order, at
what sizes* — and not enough to answer anything else.

---

## The harness works

```
$ python3 tools/alloc_trace.py --sboot sboot.bin --mode decode --image logo.jpg
run: returned
real unmapped faults: 0
malloc_core calls: 7
```

Two protections make the trace trustworthy:

- **Peripheral probes are absorbed, real faults abort.** S-Boot probes
  registers at `0x13A00000` and reads the UART at `0x14CC0120`
  (`earlyprintk=exynos,0x14C10000`). Those are mapped as scratch. A fault
  anywhere else stops the run, because a trace produced by wrong stubs would be
  worse than no trace.
- **The linear run is clean.** Booting from `_start` executed **40,000,000
  instructions with zero real faults**, which validates the memory map before
  any conclusion is drawn from the decoder path.

---

## Measured: the stock images

| image | quant | huffman | JFIF | allocations | sizes |
|---|---|---|---|---|---|
| `logo.jpg` | 1 | 1 | no | **7** | `54 700 3f90 510 3010 3010 3010` |
| `download.jpg` | 1 | 1 | no | **7** | same shape |
| `warning.jpg` | 1 | 1 | no | **7** | same shape |
| `lpm.jpg` | 2 | 4 | yes | **9** | `54 700 3f90 c10 c10 510 7810 1e10 1e10` |

Callers, identical across images:

```
0x23E37B9C  ->   0x54    ( 84 B)   decoder handle
0x23E36ECC  ->   0x700   (1792 B)  , then 0x3F90 (16272 B)   quantisation
0x23E376E0  ->  0x510 / 0xC10 / 0x1E10 / 0x3010 / 0x7810      Huffman tables
```

The pattern is clear and is exactly what the calibration needs: **the number and
sizes of the later allocations are a function of how many quantisation and
Huffman tables the image declares.** One quant + one Huffman table gives 7
allocations; two quant + four Huffman tables gives 9, with different sizes.

---

## This corrects an earlier warning of mine

`docs/SAFETY.md` said, in cautious terms, that a Pillow-built logo might trace
differently from Samsung's because Pillow emits a JFIF APP0 and more tables.
Measured:

| encoding | allocations |
|---|---|
| stock Samsung `logo.jpg` | **7** |
| Pillow, `quality=100, subsampling=0` | **7** |
| Pillow, `quality=95, subsampling=2` | **9** |

So the honest version is sharper than what I wrote before:

- **The warning is real, but it is not about Pillow as such.** It is about the
  *table count*. An image with two quantisation tables traces differently from
  one with one, whoever encoded it.
- **Pillow at `quality=100, subsampling=0` matches the stock image exactly** —
  7 allocations, same shape. That is a usable encoding for a forged logo.
- **Pillow's default quality (95) does not.** It produces 9.

The rule for the forged image is therefore: encode so that the table count
matches the trace the calibration was solved against, and *verify* it by trace,
not by assumption.

---

## The block search: a negative result worth recording

`tools/solve_block.py` swept 384 candidate block positions across the seam rows
(2032 and 2040, every 8 columns). **Zero of them changed the allocation
sequence.**

That is not a failed search, it is the answer to a hypothesis: **allocation is
driven by the image header, not by pixel content.** The quantisation and Huffman
table counts decide every allocation; an 8x8 block of pixels cannot change how
many chunks the decoder asks for. The block's job must therefore be the *bytes
written*, which is the part the current harness does not model.

So the earlier framing was wrong in a useful way: the block is not a lever on the
allocation sequence, it is a lever on the entropy-decoded output.

## A liar header: the decoder did not corrupt anything

Tested directly. A 1,177-byte JPEG whose SOF claimed 1536x2048 was fed to the
real decoder:

```
allocations: 9 (same as lpm.jpg)
fault: pc=0x23E045D8 addr=0x00000008
```

It faulted — but at a **NULL dereference in the callback dispatcher**
(`0x23E045C8`: `ldr r3,[r4]` -> literal `0x23ECD034` -> `ldr r3,[r3,#8]` ->
`blx r3`), not at a controlled write. `0x23ECD034` is `.bss`, zero at rest, and
only holds a valid pointer once the decoder's callbacks are registered — which
this harness does not do.

**So this is my harness's limitation, not evidence about the CVE.** It is
recorded because the opposite conclusion would have been easy and wrong to draw:
a fault on a lying header looks like the vulnerability working.

## What is not established

- **The monotonic allocator is not the real free-list.** Sizes and order are
  faithful; addresses are not. A calibration that depended on exact addresses
  would need the real free-list, and that has not been done.
- **`r0` after `jpeg_parse` returns is not clearly a status.** The stock logo
  returns `0x14`; other images return heap pointers such as `0x24F009C0`.
  `image_decode` tests `cmp r0,#1`, so a value of `20` would not read as success
  — either `r0` is not the status at this return path, or something is
  unmodelled. It is recorded as measured, not interpreted.
- **The DCT/IDCT engine is not modelled.** The trace covers allocation, which is
  what the exploit perturbs. It does not cover pixel output, so nothing here
  says the decoded image is correct.
- **The forged block has not been solved.** That is the next step and it needs
  this harness plus a search over the 8×8 block, against the specific encoding
  the forged logo will use.

---

## Reproducing

```sh
# extract a stock image first; firmware is never committed
python3 -c "import tarfile;t=tarfile.open('param.bin');\
open('logo.jpg','wb').write(t.extractfile([m for m in t.getmembers() if m.name=='logo.jpg'][0]).read())"

python3 tools/alloc_trace.py --sboot sboot.bin --mode decode --image logo.jpg
python3 tools/alloc_trace.py --sboot sboot.bin --mode linear   # map validation
```

Traces are stored in `docs/traces/*.json`.
