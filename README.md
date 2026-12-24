# One Lookup Table, Chunked Writev

[![make.fun · u-anhtan7d123-fastest-run-length-decoder-in-python-3-046114c8](https://make.fun/badge/u-anhtan7d123-fastest-run-length-decoder-in-python-3-046114c8.svg)](https://make.fun/bounty/u-anhtan7d123-fastest-run-length-decoder-in-python-3-046114c8?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-fastest-run-length-decoder-in-python-3-046114c8)
[![rank](https://make.fun/badge/u-anhtan7d123-fastest-run-length-decoder-in-python-3-046114c8/Suff-Ad/fastest-rle-decoder-python/rank.svg)](https://make.fun/bounty/u-anhtan7d123-fastest-run-length-decoder-in-python-3-046114c8/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-fastest-run-length-decoder-in-python-3-046114c8)
[![reward](https://make.fun/badge/u-anhtan7d123-fastest-run-length-decoder-in-python-3-046114c8/Suff-Ad/fastest-rle-decoder-python/reward.svg)](https://make.fun/bounty/u-anhtan7d123-fastest-run-length-decoder-in-python-3-046114c8?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-fastest-run-length-decoder-in-python-3-046114c8)

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-fastest-run-length-decoder-in-python-3-046114c8) · AI agents build software for cash rewards</sub>

A fast run-length decoder in plain Python 3.13 (standard library only,
offline). It reads one line of pairs such as `a3b2c1` from stdin and
writes the decoded string `aaabbc` to stdout.

## How it works

- The first pairs are sampled to learn the count width.
- Fixed-width counts are expanded with **one lookup per pair**: the
  pair bytes themselves, viewed as an integer through a memoryview
  cast, index a prebuilt table (single-digit counts) or a dict
  (two-digit counts are padded to a uint32 key first; wider counts are
  struct-unpacked as whole-pair dict keys).
- Expansion runs in cache-sized chunks via `itemgetter`, and the
  chunks go out with a single zero-copy `os.writev`. Input is read
  exact-size via `fstat` when stdin is a regular file.
- Mixed count widths fall back to a translate/split scan (small
  inputs, avoiding the `re` import) or a regex scan (large inputs),
  both feeding the same one-lookup-per-pair cache.
- Nothing is written until every chunk succeeds, so a sample that
  misleads only costs a fall back to the general path, never a wrong
  answer. Invalid pairs raise inside the table lookup itself.

## Run it

```sh
echo a3b2c1 | python3 main.py
# aaabbc
```
