# Dummy data, 5 years

**Nothing here is real.** Prices are simulated, and the other numbers are the same rough assumptions as in `data/dummy`.

| Part | Days | Used for |
|---|---|---|
| Train | 2021-01-01 to 2023-12-31 (1,095 days) | fitting the forecast, no trading |
| Test | 2024-01-01 to 2025-12-31 (731 days) | running and scoring the strategies, never for fitting |

The split date is `TEST_START` in `desk/config.py`.

The files and columns are the ones described in `data/dummy/README.md`, and the price rules come from `data/dummy/make_dummy.py`. The seed is different, so **the 2024 and 2025 prices here are not the ones in `data/dummy`**, and profits on the two sets can't be compared.

To rebuild it, run `python data/dummy_5y/make_dummy_5y.py`. Changing a number in `make_dummy.py` changes this set too the next time it is built.
