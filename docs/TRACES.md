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
